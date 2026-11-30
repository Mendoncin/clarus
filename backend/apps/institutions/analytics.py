"""Historical read-only Analytics v4; canonical Analytics is cohort API v5."""

import re
from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal

from config.observability.throttling import (
    ObservedScopedRateThrottle as ScopedRateThrottle,
)
from config.observability.throttling import ObservedUserRateThrottle as UserRateThrottle
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import HasActiveInstitution, IsInstitutionAdmin
from apps.assistants.models import Assistant
from apps.conversations.knowledge_gap_domains import TAXONOMY_VERSION
from apps.conversations.models import Feedback

from . import disclosure


def rounded_rate(numerator, denominator):
    return (
        float(
            (Decimal(numerator) / Decimal(denominator)).quantize(
                Decimal("0.0001"), rounding=ROUND_HALF_EVEN
            )
        )
        if denominator
        else None
    )


def feedback_analytics(*, institution_id, start, end_exclusive, assistant_id=None):
    # Retain the existing Feedback query and denominator. Related-table joins
    # validate ownership; comments and individual content are never selected.
    feedback = Feedback.objects.filter(institution_id=institution_id)
    if assistant_id is not None:
        get_object_or_404(
            Assistant.objects.filter(institution_id=institution_id), pk=assistant_id
        )
        feedback = feedback.filter(message__conversation__assistant_id=assistant_id)
    counts = feedback.filter(
        created_at__gte=start,
        created_at__lt=end_exclusive,
        message__role="assistant",
        message__conversation__institution_id=institution_id,
        message__conversation__assistant__institution_id=institution_id,
    ).aggregate(
        total=Count("pk"),
        positive=Count("pk", filter=Q(rating=Feedback.Rating.POSITIVE)),
        negative=Count("pk", filter=Q(rating=Feedback.Rating.NEGATIVE)),
    )
    for rating in ("positive", "negative"):
        counts[f"{rating}_rate"] = rounded_rate(counts[rating], counts["total"])
    return {
        "definitions_version": 4,
        "window": {"start": start, "end_exclusive": end_exclusive, "timezone": "UTC"},
        "scope": {"assistant_id": assistant_id},
        "feedback": counts,
    }


class AnalyticsFeedbackSerializer(serializers.Serializer):
    positive = serializers.IntegerField(min_value=0)
    negative = serializers.IntegerField(min_value=0)
    total = serializers.IntegerField(min_value=0)
    positive_rate = serializers.FloatField(min_value=0, max_value=1, allow_null=True)
    negative_rate = serializers.FloatField(min_value=0, max_value=1, allow_null=True)


class DisclosureSerializer(serializers.Serializer):
    state = serializers.ChoiceField(choices=disclosure.STATES)
    code = serializers.ChoiceField(
        choices=[code for _, code in disclosure.BANDS], required=False
    )
    approximate = serializers.BooleanField(required=False)
    lower_percent = serializers.IntegerField(min_value=0, max_value=95, required=False)
    upper_percent = serializers.IntegerField(min_value=5, max_value=100, required=False)
    upper_inclusive = serializers.BooleanField(required=False)

    def to_internal_value(self, data):
        if not isinstance(data, dict) or set(data) - set(self.fields):
            raise serializers.ValidationError("Invalid disclosure fields.")
        return super().to_internal_value(data)

    def validate(self, attrs):
        code = attrs["state"]
        expected = {"state"}
        if code == "band":
            expected |= {"code", "approximate"}
        elif code == "interval":
            expected |= {
                "lower_percent",
                "upper_percent",
                "upper_inclusive",
                "approximate",
            }
            lower, upper = (
                attrs.get("lower_percent", -1),
                attrs.get("upper_percent", -1),
            )
            if (
                lower % 5
                or upper != lower + 5
                or attrs.get("upper_inclusive") != (upper == 100)
            ):
                raise serializers.ValidationError("Invalid disclosure interval.")
        if set(attrs) != expected or (
            code in {"band", "interval"} and attrs.get("approximate") is not True
        ):
            raise serializers.ValidationError("Invalid disclosure shape.")
        return attrs


class AnalyticsUtilizationSerializer(serializers.Serializer):
    conversations_started = DisclosureSerializer()
    messages = DisclosureSerializer()


class AnalyticsThemeSerializer(serializers.Serializer):
    category = serializers.ChoiceField(
        choices=[
            "service_channels",
            "required_documents",
            "deadlines",
            "procedures",
            "requirements",
        ]
    )
    state = serializers.ChoiceField(choices=["recurring"])


class AnalyticsKnowledgeSerializer(serializers.Serializer):
    state = serializers.ChoiceField(
        choices=[
            "classified",
            "insufficient_data",
            "not_classified",
            "not_consolidated",
            "withheld_by_policy",
        ]
    )
    taxonomy_version = serializers.IntegerField(
        min_value=TAXONOMY_VERSION, max_value=TAXONOMY_VERSION
    )
    coverage = serializers.ChoiceField(choices=["partial"])
    themes = AnalyticsThemeSerializer(many=True)


class AnalyticsQualitySerializer(serializers.Serializer):
    feedback = AnalyticsFeedbackSerializer()
    feedback_semantics = serializers.ChoiceField(
        choices=["current_state_by_created_at"]
    )
    fallback = DisclosureSerializer()


class AnalyticsPublicationSerializer(serializers.Serializer):
    state = serializers.ChoiceField(
        choices=["published", "not_consolidated", "withheld_by_policy", "not_published"]
    )
    published_at = serializers.DateTimeField(required=False)


class InstitutionAnalyticsSerializer(serializers.Serializer):
    definitions_version = serializers.IntegerField(min_value=4, max_value=4)
    policy_version = serializers.CharField()
    month = serializers.RegexField(r"^[0-9]{4}-[0-9]{2}$")
    available_months = serializers.ListField(child=serializers.CharField())
    publication = AnalyticsPublicationSerializer()
    utilization = AnalyticsUtilizationSerializer()
    quality = AnalyticsQualitySerializer()
    knowledge = AnalyticsKnowledgeSerializer()


def validate_public_payload(payload):
    """Reject unknown fields and inappropriate states before persistence/response.

    DRF output projection alone would silently discard an accidentally raw field.
    """
    from apps.conversations.knowledge_gaps import CATEGORIES

    if set(payload) != {"utilization", "fallback", "knowledge"}:
        raise ValueError("Invalid publication payload")
    if set(payload["utilization"]) != {"conversations_started", "messages"}:
        raise ValueError("Invalid utilization payload")
    for metric in [*payload["utilization"].values(), payload["fallback"]]:
        serializer = DisclosureSerializer(data=metric)
        if not serializer.is_valid():
            raise ValueError("Invalid disclosure payload")
    for metric in payload["utilization"].values():
        if metric["state"] in {"interval", "recurring", "not_classified"}:
            raise ValueError("Invalid count disclosure")
    if payload["fallback"]["state"] in {"band", "recurring", "not_classified"}:
        raise ValueError("Invalid rate disclosure")
    knowledge = payload["knowledge"]
    serializer = AnalyticsKnowledgeSerializer(data=knowledge)
    if (
        set(knowledge) != {"state", "coverage", "taxonomy_version", "themes"}
        or not serializer.is_valid()
    ):
        raise ValueError("Invalid knowledge payload")
    codes = []
    for theme in knowledge["themes"]:
        if set(theme) != {"category", "state"}:
            raise ValueError("Invalid theme payload")
        codes.append(theme["category"])
    if len(set(codes)) != len(codes) or codes != sorted(
        codes, key=lambda c: CATEGORIES[c]
    ):
        raise ValueError("Invalid theme order")
    if knowledge["state"] != "classified" and codes:
        raise ValueError("Invalid suppressed themes")
    return payload


class InstitutionAnalyticsView(APIView):
    permission_classes = [IsAuthenticated, HasActiveInstitution, IsInstitutionAdmin]
    throttle_classes = [UserRateThrottle, ScopedRateThrottle]
    throttle_scope = "institution_analytics"
    http_method_names = ["get", "head", "options"]

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "private, no-store"
        return response

    @extend_schema(
        parameters=[
            OpenApiParameter(
                "month",
                str,
                pattern=r"^[0-9]{4}-[0-9]{2}$",
                description="Mês UTC completo, YYYY-MM. Sem mês: último elegível no calendário. Disponível no oitavo dia do mês seguinte.",
            )
        ],
        description=(
            "Privacy boundary: differential privacy covers only protected H/F/T metrics with add/remove adjacency of one complete Conversation and eligible derived records, not an individual person or the whole platform. "
            "A person contributing k Conversations has a group-privacy bound degrading with k. Login, anonymous sessions, IP throttling and Widget limits do not reliably bound contributions per person. "
            "Feedback is exact, institution-scoped and outside differential privacy; comments and timestamps retain participation-correlation risk. No person-level bounding is implemented. F08 residual acceptance pending. "
            "D-N1(a): v5 canônica em GET /api/institution/analytics/cohorts/. Esta interface v4 é exclusivamente de leitura histórica; novas publicações e reservas v4 estão permanentemente retiradas, sem flag de reativação. Somente month; period/start/end/assistant são rejeitados (400). "
            "Snapshots v4 medidos conservam a proteção geométrica histórica, os limites de contribuição por Conversation, faixas e supressão; registros legados não ganham certificação retroativa. A leitura depende da compatibilidade do perfil e das permissões existentes. "
            "GET e HEAD somente consultam: não publicam nem alteram orçamento, retenção ou cobertura. "
            "Nenhuma consulta publica ou reconcilia orçamento. not_published indica mês elegível sem snapshot nem release histórico; "
            "not_consolidated indica prazo mensal ainda aberto; withheld_by_policy indica bloqueio ou incompatibilidade. "
            "O mês de criação institucional pode ser parcial. Snapshots, releases e orçamento antigos são preservados; histórico v4 incompatível continua bloqueando novas releases v5. "
            "Conhecimento usa histórico operacional independente; coverage=partial não garante processamento completo. "
            "Falhas individuais não determinam disponibilidade temática. "
            "Feedback mantém estado atual por Feedback.created_at; sem histórico de votos. "
            "available_months representa elegibilidade do calendário global, não existência de publicação nem elegibilidade institucional. "
            "Sem identidades ou textos privados; "
            "sem garantia universal de anonimato, proteção por pessoa ou DP para Feedback/plataforma inteira. T depende de certificação humana independente e aprovação de domínio; permanecem pendentes. Cache-Control: private, no-store."
        ),
        responses={
            200: InstitutionAnalyticsSerializer,
            **{
                code: OpenApiResponse(description=description)
                for code, description in {
                    400: "Mês inválido, incompleto/futuro ou parâmetro incompatível/repetido.",
                    401: "Autenticação necessária.",
                    403: "Administrador e instituição ativos necessários.",
                    404: "Mês anterior ao início do suporte no calendário.",
                    429: "Limite de consultas excedido.",
                    503: "Publicação indisponível por falha operacional ou evidência contábil inconsistente; sem reparo automático.",
                }.items()
            },
        },
    )
    def get(self, request):
        from .monthly import analytics_month, monthly_report

        now = timezone.now()
        if set(request.query_params) - {"month"} or any(
            len(v) != 1 for _, v in request.query_params.lists()
        ):
            raise serializers.ValidationError(
                {"month": "Use somente month=AAAA-MM, sem repetição."}
            )
        value = request.query_params.get("month")
        month = None
        if value is not None:
            try:
                if not re.fullmatch(r"[0-9]{4}-[0-9]{2}", value):
                    raise ValueError
                month = date.fromisoformat(value + "-01")
            except ValueError:
                raise serializers.ValidationError(
                    {"month": "Informe um mês válido no formato AAAA-MM."}
                ) from None
        month = analytics_month(month, now=now)
        data = monthly_report(
            institution_id=request.user.institution_id, month=month, now=now
        )
        return Response(InstitutionAnalyticsSerializer(data).data)
