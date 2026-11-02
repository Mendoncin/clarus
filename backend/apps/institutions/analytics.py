"""Restricted institutional Analytics: authorized Feedback aggregates only."""

import re
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Decimal

from django.db.models import Count, Q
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
from apps.conversations.models import Feedback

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
        "definitions_version": 3,
        "window": {"start": start, "end_exclusive": end_exclusive, "timezone": "UTC"},
        "scope": {"assistant_id": assistant_id},
        "feedback": counts,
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


class InstitutionAnalyticsSerializer(serializers.Serializer):
    definitions_version = serializers.IntegerField(min_value=3, max_value=3)
    window = AnalyticsWindowSerializer()
    scope = AnalyticsScopeSerializer()
    feedback = AnalyticsFeedbackSerializer()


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
            "v3: volumes e taxas de Conversation/Message/fallback não estão autorizados e foram "
            "removidos do contrato, sem placeholders ou cálculos ocultos. Feedback usa somente seu "
            "próprio total como denominador. Não retorna comentários, conteúdo ou identidades. "
            "Isolamento institucional não elimina inferência interna; não há alegação de anonimato "
            "ou aceitação de risco de divulgação irrestrita. O resumo operacional não muda. "
            "Parâmetros desconhecidos, "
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
