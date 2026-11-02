"""Authorized exact institutional aggregates, without record-level disclosure."""

import re
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Decimal

from django.db.models import Count, Min, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import (
    OpenApiParameter,
    OpenApiResponse,
    OpenApiTypes,
    extend_schema,
)
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle, UserRateThrottle
from rest_framework.views import APIView

from apps.accounts.permissions import HasActiveInstitution, IsInstitutionAdmin
from apps.assistants.models import Assistant
from apps.conversations.classification import insufficient_context_predicate
from apps.conversations.models import Conversation, Feedback, Message

PERIODS = {"7d": 7, "30d": 30, "90d": 90}
FILTERS = {"period", "start", "end", "assistant"}


def analytics_filters(params, *, now):
    """Return one validated UTC window and a bounded optional Assistant ID."""
    if set(params) - FILTERS or any(len(values) != 1 for _, values in params.lists()):
        raise serializers.ValidationError(
            {"non_field_errors": "Parâmetros desconhecidos ou repetidos."}
        )
    today = now.astimezone(UTC).date()
    custom = "start" in params or "end" in params
    if custom:
        if "period" in params or not {"start", "end"} <= set(params):
            raise serializers.ValidationError(
                {
                    "non_field_errors": "Informe início e fim juntos, sem período predefinido."
                }
            )
        dates = {}
        for field in ("start", "end"):
            value = params[field]
            try:
                if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
                    raise ValueError
                dates[field] = date.fromisoformat(value)
            except ValueError:
                raise serializers.ValidationError(
                    {field: "Informe uma data válida no formato AAAA-MM-DD."}
                ) from None
        start, end = dates["start"], dates["end"]
        future = {
            field: "Datas futuras não são permitidas."
            for field, day in dates.items()
            if day > today
        }
        if future:
            raise serializers.ValidationError(future)
        if start > end or (end - start).days + 1 > 366:
            raise serializers.ValidationError(
                {"start": "Use um intervalo ordenado de até 366 dias de calendário."}
            )
    else:
        period = params.get("period", "30d")
        if period not in PERIODS:
            raise serializers.ValidationError({"period": "Escolha 7d, 30d ou 90d."})
        start, end = today - timedelta(days=PERIODS[period] - 1), today
    assistant_id = None
    if "assistant" in params:
        value = params["assistant"]
        if not re.fullmatch(r"[1-9][0-9]{0,18}", value) or int(value) >= 2**63:
            raise serializers.ValidationError(
                {"assistant": "Informe um ID positivo válido."}
            )
        assistant_id = int(value)
    return (
        datetime.combine(start, datetime.min.time(), tzinfo=UTC),
        datetime.combine(end + timedelta(days=1), datetime.min.time(), tzinfo=UTC),
        assistant_id,
    )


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


def activity_analytics(*, institution_id, start, end_exclusive, assistant_id=None):
    conversations = Conversation.objects.filter(
        institution_id=institution_id,
        assistant__institution_id=institution_id,
    )
    messages = Message.objects.filter(
        conversation__institution_id=institution_id,
        conversation__assistant__institution_id=institution_id,
    )
    if assistant_id is not None:
        conversations = conversations.filter(assistant_id=assistant_id)
        messages = messages.filter(conversation__assistant_id=assistant_id)
    # MIN sees the complete USER history before HAVING applies the window.
    # Empty Conversations and ASSISTANT-only history have a NULL first question.
    started = (
        conversations.annotate(
            first_user_at=Min(
                "messages__created_at", filter=Q(messages__role=Message.Role.USER)
            )
        )
        .filter(first_user_at__gte=start, first_user_at__lt=end_exclusive)
        .count()
    )
    counts = messages.filter(
        created_at__gte=start, created_at__lt=end_exclusive
    ).aggregate(
        total=Count("pk"),
        user=Count("pk", filter=Q(role=Message.Role.USER)),
        assistant=Count("pk", filter=Q(role=Message.Role.ASSISTANT)),
        fallback_count=Count("pk", filter=insufficient_context_predicate()),
    )
    fallback = counts.pop("fallback_count")
    return {
        "conversations": {"started": started},
        "messages": counts,
        "knowledge": {
            "fallback_count": fallback,
            "fallback_rate": rounded_rate(fallback, counts["assistant"]),
            "insufficient_context_count": fallback,
        },
    }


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
        "definitions_version": 2,
        "window": {"start": start, "end_exclusive": end_exclusive, "timezone": "UTC"},
        "scope": {"assistant_id": assistant_id},
        "feedback": counts,
        **activity_analytics(
            institution_id=institution_id,
            start=start,
            end_exclusive=end_exclusive,
            assistant_id=assistant_id,
        ),
    }


class AnalyticsWindowSerializer(serializers.Serializer):
    start = serializers.DateTimeField(default_timezone=UTC)
    end_exclusive = serializers.DateTimeField(default_timezone=UTC)
    timezone = serializers.CharField()


class AnalyticsScopeSerializer(serializers.Serializer):
    assistant_id = serializers.IntegerField(allow_null=True)


class AnalyticsFeedbackSerializer(serializers.Serializer):
    positive = serializers.IntegerField(min_value=0)
    negative = serializers.IntegerField(min_value=0)
    total = serializers.IntegerField(min_value=0)
    positive_rate = serializers.FloatField(min_value=0, max_value=1, allow_null=True)
    negative_rate = serializers.FloatField(min_value=0, max_value=1, allow_null=True)


class AnalyticsConversationsSerializer(serializers.Serializer):
    started = serializers.IntegerField(
        min_value=0,
        help_text="Conversas cujo primeiro USER Message persistido ocorre na janela. Exclui Conversas vazias; não conta pessoas.",
    )


class AnalyticsMessagesSerializer(serializers.Serializer):
    total = serializers.IntegerField(min_value=0)
    user = serializers.IntegerField(min_value=0)
    assistant = serializers.IntegerField(min_value=0)


class AnalyticsKnowledgeSerializer(serializers.Serializer):
    fallback_count = serializers.IntegerField(min_value=0)
    fallback_rate = serializers.FloatField(
        min_value=0,
        max_value=1,
        allow_null=True,
        help_text="Fallback/ASSISTANT Messages na janela; null se não houver respostas.",
    )
    insufficient_context_count = serializers.IntegerField(
        min_value=0,
        help_text="Igual a fallback_count; indicador quantitativo, sem identificação de temas.",
    )


class InstitutionAnalyticsSerializer(serializers.Serializer):
    definitions_version = serializers.IntegerField(min_value=2, max_value=2)
    window = AnalyticsWindowSerializer()
    scope = AnalyticsScopeSerializer()
    conversations = AnalyticsConversationsSerializer()
    messages = AnalyticsMessagesSerializer()
    feedback = AnalyticsFeedbackSerializer()
    knowledge = AnalyticsKnowledgeSerializer()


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
                "period",
                str,
                enum=list(PERIODS),
                description="Padrão 30d. Dias de calendário UTC incluindo hoje. Não combine com start/end.",
            ),
            OpenApiParameter(
                "start",
                OpenApiTypes.DATE,
                description="AAAA-MM-DD UTC, inclusivo. Exige end; sem period. Até 366 dias, sem datas futuras.",
            ),
            OpenApiParameter(
                "end",
                OpenApiTypes.DATE,
                description="AAAA-MM-DD UTC, dia final inclusivo; end_exclusive é a meia-noite seguinte.",
            ),
            OpenApiParameter(
                "assistant",
                int,
                description="ID positivo de Assistente da Instituição autenticada. Inacessível/inexistente: 404.",
            ),
        ],
        description=(
            "Somente administradores institucionais ativos. Token ou sessão Django. "
            "Estado atual de Feedback criado em start <= created_at < end_exclusive, UTC. "
            "Alterar uma avaliação modifica seu período original, sem histórico de votos. "
            "Taxas: avaliação/total de Feedback, frações JSON [0,1], arredondamento half-even "
            "a quatro casas; null quando total=0. Feedback é voluntário, sem representatividade garantida. "
            "v2: Conversas iniciadas pelo primeiro USER Message em todo o histórico; Messages e fallback "
            "por Message.created_at na mesma janela. Fallback exige role ASSISTANT, sources=[] e igualdade "
            "exata ao texto determinístico; a comparação ocorre no banco, sem selecionar conteúdo. "
            "Taxa de fallback usa ASSISTANT Messages, null se zero. insufficient_context_count é o mesmo "
            "evento, não temas concretos. Contagens exatas por Instituição/Assistente têm risco residual "
            "aceito de inferência por subtração; não são anônimas. Sem conteúdo, identidades, detalhamento "
            "individual ou por canal. O resumo operacional não muda. Parâmetros desconhecidos, "
            "repetidos e combinações ambíguas retornam 400. Sem cache. Limite institution_analytics "
            "por usuário (padrão 30/min), além do limite global."
        ),
        responses={
            200: InstitutionAnalyticsSerializer,
            400: OpenApiResponse(
                description="Filtros inválidos, desconhecidos, repetidos ou ambíguos."
            ),
            401: OpenApiResponse(
                description="Token ou sessão Django válidos necessários."
            ),
            403: OpenApiResponse(
                description="Administrador institucional e Instituição ativa necessários."
            ),
            404: OpenApiResponse(
                description="Assistente inexistente ou inacessível na Instituição autenticada."
            ),
            429: OpenApiResponse(
                description="Limite por usuário excedido; Retry-After quando disponível."
            ),
        },
    )
    def get(self, request):
        start, end, assistant_id = analytics_filters(
            request.query_params, now=timezone.now()
        )
        data = feedback_analytics(
            institution_id=request.user.institution_id,
            start=start,
            end_exclusive=end,
            assistant_id=assistant_id,
        )
        return Response(InstitutionAnalyticsSerializer(data).data)
