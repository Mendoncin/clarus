from django.shortcuts import get_object_or_404
from drf_spectacular.utils import (
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
    extend_schema_view,
)
from rest_framework import generics, mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.accounts.permissions import HasActiveInstitution, IsInstitutionAdmin
from apps.assistants.generation import GenerationError, TransientGenerationError
from apps.conversations import turns
from apps.conversations.classification import is_insufficient_context
from apps.conversations.feedback_views import feedback_response
from apps.conversations.models import Conversation
from apps.conversations.public_identifiers import PublicConversationLookupMixin
from apps.conversations.serializers import (
    FEEDBACK_REQUEST,
    DomainErrorSerializer,
    FeedbackSerializer,
)
from apps.documents.embeddings import EmbeddingError

from .authentication import (
    HasIntegrationCredential,
    HasIntegrationSession,
    IntegrationCredentialAuthentication,
    IntegrationSessionAuthentication,
    credential_failure,
    session_failure,
    unavailable,
)
from .credentials import (
    CredentialCapacity,
    IntegrationUnavailable,
    InvalidIntegrationCredential,
    InvalidIntegrationSession,
    create_credential,
    issue_session,
    revoke_credential,
)
from .models import Integration
from .serializers import (
    EMPTY_REQUEST,
    EXCHANGE_REQUEST,
    INTEGRATION_CREATE_REQUEST,
    INTEGRATION_UPDATE_REQUEST,
    QUESTION_REQUEST,
    REVOKE_REQUEST,
    CredentialIssuedSerializer,
    CredentialSerializer,
    EmptySerializer,
    IntegrationConversationSerializer,
    IntegrationMessageSerializer,
    IntegrationQuestionSerializer,
    IntegrationSerializer,
    IntegrationSessionIssuedSerializer,
    IntegrationTurnSerializer,
    RevokeCredentialSerializer,
    SessionExchangeSerializer,
    UUIDIntegrationConversationSerializer,
    UUIDIntegrationMessageSerializer,
    UUIDIntegrationTurnSerializer,
)
from .throttling import (
    ConversationCreationThrottle,
    ExchangeThrottle,
    FeedbackAttemptThrottle,
    FeedbackSessionThrottle,
    MessageAttemptThrottle,
    MessageReadThrottle,
    MessageThrottle,
)

ERRORS = {
    code: OpenApiResponse(description=detail)
    for code, detail in {
        400: "Standard DRF validation errors; unsupported fields rejected.",
        401: "Missing, invalid, expired or revoked integration session: integration_session_invalid.",
        404: "integration_unavailable, inaccessible Conversation, or invalid pagination page.",
        429: "Rate limited; Retry-After when applicable. No turn side effects.",
    }.items()
}
EXCHANGE_ERRORS = {
    **ERRORS,
    401: OpenApiResponse(
        response=DomainErrorSerializer,
        description="Missing, malformed, incorrect or revoked credential: integration_credential_invalid.",
    ),
    404: OpenApiResponse(
        response=DomainErrorSerializer,
        description="Unavailable Integration, Assistant or Institution: integration_unavailable.",
    ),
}
ADMIN_ERRORS = {
    **ERRORS,
    401: OpenApiResponse(
        description="Missing, invalid or inactive institutional User authentication."
    ),
    404: OpenApiResponse(
        description="Integration or credential not found in the administrator's Institution, or invalid pagination page."
    ),
    403: OpenApiResponse(
        description="Active Institution and institutional administrator role required."
    ),
}


@extend_schema_view(
    list=extend_schema(
        responses={200: IntegrationSerializer(many=True), **ADMIN_ERRORS}
    ),
    retrieve=extend_schema(responses={200: IntegrationSerializer, **ADMIN_ERRORS}),
    create=extend_schema(
        request={"application/json": INTEGRATION_CREATE_REQUEST},
        responses={201: IntegrationSerializer, **ADMIN_ERRORS},
    ),
    partial_update=extend_schema(
        request={"application/json": INTEGRATION_UPDATE_REQUEST},
        responses={200: IntegrationSerializer, **ADMIN_ERRORS},
    ),
)
class IntegrationViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = IntegrationSerializer
    permission_classes = [IsAuthenticated, HasActiveInstitution, IsInstitutionAdmin]
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Integration.objects.none()
        return Integration.objects.filter(
            institution_id=self.request.user.institution_id
        ).order_by("id")

    def perform_create(self, serializer):
        serializer.save(institution=self.request.user.institution)

    @extend_schema(
        methods=["GET"],
        responses={200: CredentialSerializer(many=True), **ADMIN_ERRORS},
    )
    @extend_schema(
        methods=["POST"],
        request={"application/json": EMPTY_REQUEST},
        responses={
            201: CredentialIssuedSerializer,
            **ADMIN_ERRORS,
            409: DomainErrorSerializer,
        },
    )
    @action(detail=True, methods=["get", "post"], serializer_class=CredentialSerializer)
    def credentials(self, request, pk=None):
        integration = self.get_object()
        if request.method in ("GET", "HEAD"):
            page = self.paginate_queryset(
                integration.credentials.order_by("created_at", "key_id")
            )
            return self.get_paginated_response(
                CredentialSerializer(page, many=True).data
            )
        serializer = EmptySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            credential, plaintext = create_credential(integration)
        except CredentialCapacity:
            return Response(
                {
                    "detail": "At most two active credentials are allowed.",
                    "code": "integration_credential_limit",
                },
                status=409,
            )
        return Response(
            CredentialIssuedSerializer(
                {
                    "key_id": credential.key_id,
                    "credential": plaintext,
                    "created_at": credential.created_at,
                }
            ).data,
            status=201,
            headers={"Cache-Control": "no-store"},
        )

    @extend_schema(
        request={"application/json": REVOKE_REQUEST},
        responses={200: CredentialSerializer, **ADMIN_ERRORS},
    )
    @action(
        detail=True,
        methods=["post"],
        url_path=r"credentials/(?P<key_id>[A-Za-z0-9_-]{12})/revoke",
        serializer_class=RevokeCredentialSerializer,
    )
    def revoke(self, request, pk=None, key_id=None):
        integration = self.get_object()
        credential = get_object_or_404(integration.credentials, key_id=key_id)
        serializer = RevokeCredentialSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        revoke_credential(credential, **serializer.validated_data)
        return Response(CredentialSerializer(credential).data)


class IntegrationSessionView(generics.GenericAPIView):
    authentication_classes = [IntegrationCredentialAuthentication]
    permission_classes = [HasIntegrationCredential]
    throttle_classes = [ExchangeThrottle]
    serializer_class = SessionExchangeSerializer
    http_method_names = ["post", "options"]

    @extend_schema(
        request={"application/json": EXCHANGE_REQUEST},
        responses={201: IntegrationSessionIssuedSerializer, **EXCHANGE_ERRORS},
    )
    def post(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            session, token = issue_session(
                credential=request.auth, **serializer.validated_data
            )
        except InvalidIntegrationCredential:
            raise credential_failure() from None
        except IntegrationUnavailable:
            raise unavailable() from None
        return Response(
            IntegrationSessionIssuedSerializer(
                {"token": token, "expires_at": session.expires_at}
            ).data,
            status=201,
            headers={"Cache-Control": "no-store"},
        )


@extend_schema(
    description="Internal shared conversation operations; only the UUID v2 view is routed.",
)
@extend_schema_view(
    list=extend_schema(
        responses={200: IntegrationConversationSerializer(many=True), **ERRORS}
    )
)
class IntegrationConversationViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    conversation_serializer = IntegrationConversationSerializer
    message_serializer = IntegrationMessageSerializer
    authentication_classes = [IntegrationSessionAuthentication]
    permission_classes = [HasIntegrationSession]
    throttle_classes = []
    serializer_class = IntegrationConversationSerializer
    http_method_names = ["get", "post", "put", "head", "options"]

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "no-store"
        return response

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Conversation.objects.none()
        return turns.external_conversations(self.request.auth).order_by(
            "-updated_at", "-id"
        )

    def get_throttles(self):
        if self.action in ("list", "retrieve") and self.request.method in (
            "GET",
            "HEAD",
        ):
            return [MessageReadThrottle()]
        if self.action == "feedback":
            return [FeedbackAttemptThrottle()]
        if self.action == "messages":
            return (
                [MessageAttemptThrottle()]
                if self.request.method == "POST"
                else [MessageReadThrottle()]
            )
        return []

    def _check_operation_throttle(self, request, throttle):
        # Called only after input validation (and scoped lookup for messages).
        # Keep DRF's standard 429 representation and Retry-After calculation.
        if not throttle.allow_request(request, self):
            self.throttled(request, wait=throttle.wait())

    @extend_schema(
        description="Create an identity-owned Conversation. After body validation, two-phase limits apply: 10/hour per session and 30/day per Integration/external identity. Rejection creates no Conversation.",
        request={"application/json": EMPTY_REQUEST},
        responses={201: IntegrationConversationSerializer, **ERRORS},
    )
    def create(self, request):
        if not request.body:
            raise serializers.ValidationError(
                {"non_field_errors": ["Provide an empty JSON object."]}
            )
        serializer = EmptySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        self._check_operation_throttle(request, ConversationCreationThrottle())
        try:
            conversation = turns.start_as_external(session=request.auth)
        except InvalidIntegrationSession:
            raise session_failure() from None
        except IntegrationUnavailable:
            raise unavailable() from None
        return Response(self.conversation_serializer(conversation).data, status=201)

    @extend_schema(
        methods=["GET"],
        responses={200: IntegrationMessageSerializer(many=True), **ERRORS},
    )
    @extend_schema(
        methods=["POST"],
        description="Attempt guards (60/min per session, 180/min per trusted IP) run before scoped Conversation lookup. Inaccessible IDs return 404 without admitted-message hits. Only authorized, validated messages check the two-phase session, identity and Assistant budgets. Either stage may return 429; an admitted-budget rejection may still consume an attempt.",
        request={"application/json": QUESTION_REQUEST},
        responses={
            201: IntegrationTurnSerializer,
            **ERRORS,
            502: DomainErrorSerializer,
            503: DomainErrorSerializer,
        },
    )
    @action(
        detail=True,
        methods=["get", "post"],
        serializer_class=IntegrationMessageSerializer,
    )
    def messages(self, request, pk=None):
        conversation = self.get_object()
        if request.method in ("GET", "HEAD"):
            page = self.paginate_queryset(
                conversation.messages.select_related("feedback").order_by("id")
            )
            return self.get_paginated_response(
                self.message_serializer(page, many=True).data
            )
        serializer = IntegrationQuestionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        self._check_operation_throttle(request, MessageThrottle())
        try:
            user_message, assistant_message = turns.ask_as_external(
                session=request.auth,
                conversation_id=conversation.pk,
                question=serializer.validated_data["content"],
            )
        except Conversation.DoesNotExist:
            raise NotFound() from None
        except InvalidIntegrationSession:
            raise session_failure() from None
        except IntegrationUnavailable:
            raise unavailable() from None
        except (GenerationError, EmbeddingError) as error:
            if isinstance(error, GenerationError):
                status, code, detail = (
                    (
                        503,
                        "generation_unavailable",
                        "Generation is temporarily unavailable.",
                    )
                    if isinstance(error, TransientGenerationError)
                    else (502, "generation_failed", "Generation failed.")
                )
            else:
                status, code, detail = (
                    503,
                    "retrieval_unavailable",
                    "Retrieval is temporarily unavailable.",
                )
            return Response({"detail": detail, "code": code}, status=status)
        status = (
            "insufficient_context"
            if is_insufficient_context(assistant_message)
            else "answered"
        )
        return Response(
            {
                "status": status,
                "user_message": self.message_serializer(
                    user_message, context={"fresh_turn": True}
                ).data,
                "assistant_message": self.message_serializer(
                    assistant_message, context={"fresh_turn": True}
                ).data,
            },
            status=201,
        )

    @extend_schema(
        description="Evaluate a persisted Assistant response within the trusted Integration/external identity scope. Renewed valid sessions for the same identity retain access. Attempt guard: 60/min per IntegrationSession before Conversation/Message lookup. Independent admitted Feedback quota: 30/min per IntegrationSession; permanent credentials are not accepted.",
        parameters=[
            OpenApiParameter("message_id", int, location=OpenApiParameter.PATH)
        ],
        request={"application/json": FEEDBACK_REQUEST},
        responses={200: FeedbackSerializer, 201: FeedbackSerializer, **ERRORS},
    )
    @action(
        detail=True,
        methods=["put"],
        url_path=r"messages/(?P<message_id>[0-9]+)/feedback",
    )
    def feedback(self, request, pk=None, message_id=None):
        return feedback_response(
            self, request, self.get_object(), message_id, FeedbackSessionThrottle()
        )


# F07: shared implementation retained for v2; no public integer route exists.


@extend_schema(
    description="Secure BK-016 v2: canonical UUIDv4 Conversation/Message identifiers; existing session/identity/Institution/Assistant authorization. Legacy unversioned consumption routes were retired in F07.",
)
@extend_schema_view(
    list=extend_schema(
        responses={200: UUIDIntegrationConversationSerializer(many=True), **ERRORS}
    ),
    create=extend_schema(
        request={"application/json": EMPTY_REQUEST},
        responses={201: UUIDIntegrationConversationSerializer, **ERRORS},
    ),
    retrieve=extend_schema(
        parameters=[
            OpenApiParameter(
                "id",
                {"type": "string", "format": "uuid"},
                location=OpenApiParameter.PATH,
            )
        ],
        responses={200: UUIDIntegrationConversationSerializer, **ERRORS},
    ),
    messages=extend_schema(
        methods=["GET"],
        parameters=[
            OpenApiParameter(
                "id",
                {"type": "string", "format": "uuid"},
                location=OpenApiParameter.PATH,
            )
        ],
        responses={200: UUIDIntegrationMessageSerializer(many=True), **ERRORS},
    ),
    feedback=extend_schema(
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
        ]
    ),
)
class UUIDIntegrationConversationViewSet(
    PublicConversationLookupMixin,
    mixins.RetrieveModelMixin,
    IntegrationConversationViewSet,
):
    serializer_class = UUIDIntegrationConversationSerializer
    conversation_serializer = UUIDIntegrationConversationSerializer
    message_serializer = UUIDIntegrationMessageSerializer

    @extend_schema(
        methods=["POST"],
        description="Attempt guards (60/min per session, 180/min per trusted IP) run before scoped Conversation lookup. Inaccessible IDs return 404 without admitted-message hits. Authorized validated messages use the existing two-phase quotas.",
        parameters=[
            OpenApiParameter(
                "id",
                {"type": "string", "format": "uuid"},
                location=OpenApiParameter.PATH,
            )
        ],
        request={"application/json": QUESTION_REQUEST},
        responses={
            201: UUIDIntegrationTurnSerializer,
            **ERRORS,
            502: DomainErrorSerializer,
            503: DomainErrorSerializer,
        },
    )
    @extend_schema(
        methods=["GET"],
        parameters=[
            OpenApiParameter(
                "id",
                {"type": "string", "format": "uuid"},
                location=OpenApiParameter.PATH,
            )
        ],
        responses={200: UUIDIntegrationMessageSerializer(many=True), **ERRORS},
    )
    @action(
        detail=True,
        methods=["get", "post"],
        serializer_class=UUIDIntegrationMessageSerializer,
    )
    def messages(self, request, pk=None):
        return super().messages(request, pk=pk)

    @extend_schema(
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
        responses={200: FeedbackSerializer, 201: FeedbackSerializer, **ERRORS},
    )
    @action(
        detail=True,
        methods=["put"],
        url_path=r"messages/(?P<message_id>[^/.]+)/feedback",
    )
    def feedback(self, request, pk=None, message_id=None):
        return super().feedback(request, pk=pk, message_id=message_id)
