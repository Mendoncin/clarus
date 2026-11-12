import logging

from config.throttling import ConversationFeedbackThrottle, ConversationMessageThrottle
from django.db.models import Prefetch
from drf_spectacular.utils import (
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
    extend_schema_view,
)
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.accounts.permissions import HasActiveInstitution, IsInstitutionAdmin
from apps.assistants.generation import GenerationError, TransientGenerationError
from apps.assistants.models import Assistant
from apps.conversations.classification import is_insufficient_context
from apps.documents.embeddings import EmbeddingError

from . import turns
from .feedback_views import feedback_response
from .models import Conversation, Feedback, Message
from .public_identifiers import PublicConversationLookupMixin
from .serializers import (
    FEEDBACK_REQUEST,
    ConversationCreateSerializer,
    ConversationDetailSerializer,
    ConversationSerializer,
    DomainErrorSerializer,
    FeedbackReportSerializer,
    FeedbackSerializer,
    MessageCreateSerializer,
    MessageSerializer,
    TurnSerializer,
)

logger = logging.getLogger(__name__)
DOMAIN_RESPONSES = {code: DomainErrorSerializer for code in (409, 502, 503)}
HTTP_ERRORS = {
    400: OpenApiResponse(description="Standard DRF field validation errors."),
    401: OpenApiResponse(description="Missing, invalid or inactive User token."),
    403: OpenApiResponse(description="Active Institution required."),
    404: OpenApiResponse(description="Missing or inaccessible Conversation."),
    429: OpenApiResponse(
        description="Rate limit exceeded; Retry-After when available."
    ),
}


@extend_schema_view(
    list=extend_schema(
        parameters=[OpenApiParameter("assistant", int, required=False)],
        responses={200: ConversationSerializer(many=True), 400: HTTP_ERRORS[400]},
    ),
    retrieve=extend_schema(
        parameters=[
            OpenApiParameter(
                "id",
                {"type": "string", "format": "uuid"},
                location=OpenApiParameter.PATH,
            )
        ],
        responses={200: ConversationDetailSerializer, **HTTP_ERRORS},
    ),
)
class ConversationViewSet(
    PublicConversationLookupMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    permission_classes = [IsAuthenticated, HasActiveInstitution]
    http_method_names = ["get", "post", "put", "head", "options"]

    def get_serializer_class(self):
        if self.action == "retrieve":
            return ConversationDetailSerializer
        return ConversationSerializer

    def get_throttles(self):
        throttles = super().get_throttles()
        if self.action == "messages" and self.request.method == "POST":
            throttles.append(ConversationMessageThrottle())
        return throttles

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Conversation.objects.none()
        queryset = (
            Conversation.objects.filter(
                institution_id=self.request.user.institution_id, user=self.request.user
            )
            .select_related("assistant")
            .order_by("-updated_at", "-id")
        )
        if self.action == "list" and "assistant" in self.request.query_params:
            value = self.request.query_params["assistant"]
            try:
                assistant_id = int(value)
            except ValueError:
                raise serializers.ValidationError(
                    {"assistant": "A valid integer is required."}
                ) from None
            # Avoid database integer overflow for untrusted query values.
            if not -(2**63) <= assistant_id < 2**63:
                return queryset.none()
            queryset = queryset.filter(assistant_id=assistant_id)
        if self.action == "retrieve":
            queryset = queryset.prefetch_related(
                Prefetch(
                    "messages",
                    queryset=Message.objects.select_related("feedback").order_by("id"),
                )
            )
        return queryset

    @staticmethod
    def domain_failure(error, conversation_id=None):
        if isinstance(error, GenerationError):
            if error.args == ("generation_assistant_inactive",):
                status, code, detail = (
                    409,
                    "assistant_inactive",
                    "Assistant is inactive.",
                )
            elif isinstance(error, TransientGenerationError):
                status, code, detail = (
                    503,
                    "generation_unavailable",
                    "Generation is temporarily unavailable.",
                )
            else:
                status, code, detail = 502, "generation_failed", "Generation failed."
        else:
            status, code, detail = (
                503,
                "retrieval_unavailable",
                "Retrieval is temporarily unavailable.",
            )
        logger.warning(
            "Conversation operation failed conversation_id=%s code=%s exception_class=%s",
            conversation_id,
            code,
            type(error).__name__,
        )
        return Response({"detail": detail, "code": code}, status=status)

    @extend_schema(
        request=ConversationCreateSerializer,
        responses={
            201: ConversationSerializer,
            400: HTTP_ERRORS[400],
            401: HTTP_ERRORS[401],
            403: HTTP_ERRORS[403],
            409: DomainErrorSerializer,
            429: HTTP_ERRORS[429],
        },
    )
    def create(self, request):
        serializer = ConversationCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            conversation = turns.start_conversation(
                user=request.user, assistant_id=serializer.validated_data["assistant"]
            )
        except Assistant.DoesNotExist:
            raise serializers.ValidationError(
                {"assistant": "Invalid Assistant."}
            ) from None
        except GenerationError as error:
            return self.domain_failure(error)
        return Response(ConversationSerializer(conversation).data, status=201)

    @extend_schema(
        methods=["GET"],
        parameters=[
            OpenApiParameter(
                "id",
                {"type": "string", "format": "uuid"},
                location=OpenApiParameter.PATH,
            )
        ],
        responses={200: MessageSerializer(many=True), **HTTP_ERRORS},
    )
    @extend_schema(
        methods=["POST"],
        parameters=[
            OpenApiParameter(
                "id",
                {"type": "string", "format": "uuid"},
                location=OpenApiParameter.PATH,
            )
        ],
        request=MessageCreateSerializer,
        responses={201: TurnSerializer, **HTTP_ERRORS, **DOMAIN_RESPONSES},
    )
    @action(detail=True, methods=["get", "post"])
    def messages(self, request, pk=None):
        conversation = self.get_object()
        if request.method in ("GET", "HEAD"):
            page = self.paginate_queryset(
                conversation.messages.select_related("feedback").order_by("id")
            )
            return self.get_paginated_response(MessageSerializer(page, many=True).data)
        serializer = MessageCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            user_message, assistant_message = turns.ask(
                user=request.user,
                conversation_id=conversation.pk,
                question=serializer.validated_data["content"],
            )
        except Conversation.DoesNotExist:
            raise NotFound() from None
        except (GenerationError, EmbeddingError) as error:
            return self.domain_failure(error, conversation.pk)
        status = (
            "insufficient_context"
            if is_insufficient_context(assistant_message)
            else "answered"
        )
        return Response(
            {
                "status": status,
                "user_message": MessageSerializer(
                    user_message, context={"fresh_turn": True}
                ).data,
                "assistant_message": MessageSerializer(
                    assistant_message, context={"fresh_turn": True}
                ).data,
            },
            status=201,
        )

    @extend_schema(
        description="Evaluate a persisted Assistant response in the User's own Conversation, including historical inactive Assistants. Independent 30/min per-User Feedback quota plus the existing global authenticated-user throttle.",
        parameters=[
            OpenApiParameter(
                "id",
                {"type": "string", "format": "uuid"},
                location=OpenApiParameter.PATH,
            ),
            OpenApiParameter(
                "message_id",
                {"type": "string", "format": "uuid"},
                location=OpenApiParameter.PATH,
            ),
        ],
        request={"application/json": FEEDBACK_REQUEST},
        responses={200: FeedbackSerializer, 201: FeedbackSerializer, **HTTP_ERRORS},
    )
    @action(
        detail=True,
        methods=["put"],
        url_path=r"messages/(?P<message_id>[^/.]+)/feedback",
    )
    def feedback(self, request, pk=None, message_id=None):
        return feedback_response(
            self, request, self.get_object(), message_id, ConversationFeedbackThrottle()
        )


@extend_schema_view(
    list=extend_schema(
        parameters=[
            OpenApiParameter("assistant", int),
            OpenApiParameter("rating", str, enum=["positive", "negative"]),
        ],
        description="Institutional administrators only. Lists exact institution-scoped Feedback outside the H/F/T differential privacy mechanism. Comments and timestamps may reveal participation. No private Message content, questions, history or evaluator identities are exposed.",
        responses={
            200: FeedbackReportSerializer(many=True),
            **HTTP_ERRORS,
            404: OpenApiResponse(
                description="Requested pagination page does not exist."
            ),
            403: OpenApiResponse(
                description="Active Institution and institutional administrator role required."
            ),
        },
    ),
    retrieve=extend_schema(
        description="Institutional administrators only; Feedback must belong to their Institution. Exact Feedback is outside differential privacy; comments and timestamps may reveal participation. Private Message content and evaluator identities are excluded.",
        responses={
            200: FeedbackReportSerializer,
            **HTTP_ERRORS,
            404: OpenApiResponse(
                description="Missing or inaccessible Feedback record."
            ),
            403: OpenApiResponse(
                description="Active Institution and institutional administrator role required."
            ),
        },
    ),
)
class FeedbackViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet
):
    serializer_class = FeedbackReportSerializer
    permission_classes = [IsAuthenticated, HasActiveInstitution, IsInstitutionAdmin]
    http_method_names = ["get", "head", "options"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Feedback.objects.none()
        queryset = Feedback.objects.filter(
            institution_id=self.request.user.institution_id
        )
        if "assistant" in self.request.query_params:
            try:
                assistant_id = int(self.request.query_params["assistant"])
            except ValueError:
                raise serializers.ValidationError(
                    {"assistant": "A valid integer is required."}
                ) from None
            if not -(2**63) <= assistant_id < 2**63:
                raise serializers.ValidationError(
                    {"assistant": "A valid integer is required."}
                )
            queryset = queryset.filter(message__conversation__assistant_id=assistant_id)
        if "rating" in self.request.query_params:
            rating = self.request.query_params["rating"]
            if rating not in Feedback.Rating.values:
                raise serializers.ValidationError(
                    {"rating": "Choose positive or negative."}
                )
            queryset = queryset.filter(rating=rating)
        return queryset.select_related("message__conversation__assistant").order_by(
            "-updated_at", "-id"
        )
