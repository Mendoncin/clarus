"""Derived institutional operations and conservatively disclosed Chat activity.

No request filters, cache, individual activity timestamps or owner identifiers.
Activity uses the previous completed UTC calendar month to avoid overlapping reports.
"""

from datetime import timedelta

from django.conf import settings
from django.db.models import Count, Exists, OuterRef, Q
from django.utils import timezone
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import HasActiveInstitution, IsInstitutionAdmin
from apps.assistants.models import Assistant
from apps.conversations.models import Conversation, Feedback
from apps.documents.models import Chunk, Document
from apps.integrations.models import Integration


class ActivityCountSerializer(serializers.Serializer):
    count = serializers.IntegerField(allow_null=True)
    disclosure = serializers.ChoiceField(
        choices=["empty", "suppressed", "disclosed", "omitted"]
    )


class ActivitySerializer(serializers.Serializer):
    policy = serializers.CharField()
    window_start = serializers.DateTimeField()
    window_end = serializers.DateTimeField()
    chat = ActivityCountSerializer()
    widget = ActivityCountSerializer()
    integration = ActivityCountSerializer()


class ResourceCountsSerializer(serializers.Serializer):
    total = serializers.IntegerField()
    active = serializers.IntegerField()
    inactive = serializers.IntegerField()


class AssistantCountsSerializer(ResourceCountsSerializer):
    widget_disabled = serializers.IntegerField()


class DocumentCountsSerializer(serializers.Serializer):
    pending = serializers.IntegerField()
    processing = serializers.IntegerField()
    ready = serializers.IntegerField()
    failed = serializers.IntegerField()
    pending_without_file = serializers.IntegerField()
    ready_without_chunks = serializers.IntegerField()
    potentially_stuck = serializers.IntegerField()


class FeedbackCountsSerializer(serializers.Serializer):
    positive = serializers.IntegerField()
    negative = serializers.IntegerField()
    total = serializers.IntegerField()


class AttentionSerializer(serializers.Serializer):
    resource = serializers.ChoiceField(choices=["document", "assistant", "integration"])
    id = serializers.IntegerField()
    name = serializers.CharField()
    assistant_id = serializers.IntegerField(allow_null=True)
    assistant_name = serializers.CharField(allow_null=True)
    status = serializers.CharField()
    processing_error = serializers.CharField()
    updated_at = serializers.DateTimeField()
    reason = serializers.CharField()


class InstitutionSummarySerializer(serializers.Serializer):
    assistants = AssistantCountsSerializer()
    documents = DocumentCountsSerializer()
    integrations = ResourceCountsSerializer()
    feedback_30_days = FeedbackCountsSerializer()
    conversations = ActivitySerializer()
    attention = AttentionSerializer(many=True)
    stuck_after_minutes = serializers.IntegerField()


SAFE_PROCESSING_ERRORS = frozenset(
    {
        "corrupted_file",
        "encrypted_file",
        "invalid_encoding",
        "unsupported_format",
        "no_extractable_text",
        "file_missing",
        "storage_unavailable",
        "internal_error",
    }
)


def resource_counts(queryset):
    return queryset.aggregate(
        total=Count("pk"),
        active=Count("pk", filter=Q(is_active=True)),
        inactive=Count("pk", filter=Q(is_active=False)),
    )


def conversation_activity(institution_id, now):
    # One closed, nonoverlapping UTC window. No institution-wide total from which
    # omitted channels or small subgroups could be subtracted. No owner counts returned.
    end = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    start = (end - timedelta(days=1)).replace(day=1)
    counts = Conversation.objects.filter(
        institution_id=institution_id,
        created_at__gte=start,
        created_at__lt=end,
        user_id__isnull=False,
    ).aggregate(total=Count("pk"), owners=Count("user_id", distinct=True))
    total = counts["total"]
    disclosed = counts["owners"] >= 5
    return {
        "policy": "closed_month_chat_minimum_five_users_v1",
        "window_start": start,
        "window_end": end,
        "chat": {
            "count": total if disclosed or total == 0 else None,
            "disclosure": "empty"
            if total == 0
            else "disclosed"
            if disclosed
            else "suppressed",
        },
        # Session IDs/external identities are not evidence of independent people.
        "widget": {"count": None, "disclosure": "omitted"},
        "integration": {"count": None, "disclosure": "omitted"},
    }


class InstitutionSummaryView(APIView):
    permission_classes = [IsAuthenticated, HasActiveInstitution, IsInstitutionAdmin]

    @extend_schema(
        responses={
            200: InstitutionSummarySerializer,
            401: OpenApiResponse(
                description="Autenticação Token ou sessão necessária."
            ),
            403: OpenApiResponse(
                description="Administrador ativo de Instituição ativa necessário."
            ),
            429: OpenApiResponse(
                description="Limite de requisições por usuário excedido."
            ),
        },
        description="Resumo sem cache, exclusivamente da Instituição autenticada. Documentos: estado atual; atenção limitada a 10 recursos; processing possivelmente parado após CLARUS_DOCUMENT_STUCK_MINUTES. Feedback: created_at nos últimos 30 dias. Chat: created_at no mês calendário UTC anterior, exato apenas com cinco usuários distintos ou zero; null significa suprimido. Widget/Integrações omitidos: identidades não demonstram pessoas independentes. Sem totais complementares, janelas sobrepostas, Assistentes, donos, conteúdo ou última atividade individual. Parâmetros não alteram escopo/período.",
    )
    def get(self, request):
        institution_id = request.user.institution_id
        now = timezone.now()
        threshold = settings.CLARUS_DOCUMENT_STUCK_MINUTES
        documents = Document.objects.filter(institution_id=institution_id).annotate(
            has_chunks=Exists(
                Chunk.objects.filter(
                    institution_id=institution_id, document_id=OuterRef("pk")
                )
            )
        )
        pending_no_file = Q(status="pending", file__isnull=True)
        ready_no_chunks = Q(status="ready", has_chunks=False)
        stuck = Q(
            status="processing", updated_at__lt=now - timedelta(minutes=threshold)
        )
        document_counts = documents.aggregate(
            **{
                status: Count("pk", filter=Q(status=status))
                for status in Document.Status.values
            },
            pending_without_file=Count("pk", filter=pending_no_file),
            ready_without_chunks=Count("pk", filter=ready_no_chunks),
            potentially_stuck=Count("pk", filter=stuck),
        )
        assistants = Assistant.objects.filter(institution_id=institution_id)
        integrations = Integration.objects.filter(institution_id=institution_id)
        assistant_counts = assistants.aggregate(
            total=Count("pk"),
            active=Count("pk", filter=Q(is_active=True)),
            inactive=Count("pk", filter=Q(is_active=False)),
            widget_disabled=Count("pk", filter=Q(widget_enabled=False)),
        )
        feedback = Feedback.objects.filter(
            institution_id=institution_id, created_at__gte=now - timedelta(days=30)
        ).aggregate(
            positive=Count("pk", filter=Q(rating="positive")),
            negative=Count("pk", filter=Q(rating="negative")),
            total=Count("pk"),
        )
        attention = []
        rows = (
            documents.filter(
                Q(status="failed") | pending_no_file | ready_no_chunks | stuck
            )
            .order_by("updated_at", "id")
            .values(
                "id",
                "name",
                "assistant_id",
                "assistant__name",
                "status",
                "processing_error",
                "updated_at",
            )[:10]
        )
        for row in rows:
            reason = {
                "failed": "processing_failed",
                "pending": "pending_without_file",
                "ready": "ready_without_chunks",
                "processing": "potentially_stuck",
            }[row["status"]]
            code = row["processing_error"]
            attention.append(
                {
                    "resource": "document",
                    "id": row["id"],
                    "name": row["name"],
                    "assistant_id": row["assistant_id"],
                    "assistant_name": row["assistant__name"],
                    "status": row["status"],
                    "updated_at": row["updated_at"],
                    "reason": reason,
                    "processing_error": code
                    if code in SAFE_PROCESSING_ERRORS
                    else "internal_error"
                    if code
                    else "",
                }
            )
        remaining = 10 - len(attention)
        if remaining:
            for row in (
                assistants.filter(Q(is_active=False) | Q(widget_enabled=False))
                .order_by("id")
                .values("id", "name", "is_active", "updated_at")[:remaining]
            ):
                attention.append(
                    {
                        "resource": "assistant",
                        "id": row["id"],
                        "name": row["name"],
                        "assistant_id": row["id"],
                        "assistant_name": row["name"],
                        "status": "inactive"
                        if not row["is_active"]
                        else "widget_disabled",
                        "reason": "assistant_inactive"
                        if not row["is_active"]
                        else "widget_disabled",
                        "processing_error": "",
                        "updated_at": row["updated_at"],
                    }
                )
        remaining = 10 - len(attention)
        if remaining:
            for row in (
                integrations.filter(is_active=False)
                .order_by("id")
                .values("id", "name", "assistant_id", "assistant__name", "updated_at")[
                    :remaining
                ]
            ):
                attention.append(
                    {
                        "resource": "integration",
                        "id": row["id"],
                        "name": row["name"],
                        "assistant_id": row["assistant_id"],
                        "assistant_name": row["assistant__name"],
                        "status": "inactive",
                        "reason": "integration_inactive",
                        "processing_error": "",
                        "updated_at": row["updated_at"],
                    }
                )
        response = Response(
            InstitutionSummarySerializer(
                {
                    "assistants": assistant_counts,
                    "documents": document_counts,
                    "integrations": resource_counts(integrations),
                    "feedback_30_days": feedback,
                    "conversations": conversation_activity(institution_id, now),
                    "attention": attention,
                    "stuck_after_minutes": threshold,
                }
            ).data
        )
        response["Cache-Control"] = "private, no-store"
        return response
