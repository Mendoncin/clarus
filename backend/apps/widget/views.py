from django.core.exceptions import ValidationError
from django.http import Http404
from django.shortcuts import render
from django.utils.csp import CSP
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.clickjacking import xframe_options_exempt
from django.views.decorators.csp import csp_override
from django.views.decorators.http import require_safe
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import generics
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from apps.assistants.generation import GenerationError, TransientGenerationError
from apps.assistants.widget_config import normalize_origins
from apps.conversations import turns
from apps.conversations.serializers import DomainErrorSerializer
from apps.conversations.widget_sessions import (
    InvalidWidgetSession,
    WidgetUnavailable,
    published_assistant,
)
from apps.documents.embeddings import EmbeddingError
from apps.documents.rag import INSUFFICIENT_CONTEXT_ANSWER

from .authentication import (
    HasWidgetSession,
    WidgetSessionAuthentication,
    session_failure,
    unavailable,
)
from .serializers import (
    WidgetMessageSerializer,
    WidgetQuestionSerializer,
    WidgetSessionSerializer,
    WidgetTurnSerializer,
)
from .throttling import (
    WidgetMessageAssistantThrottle,
    WidgetMessageIPThrottle,
    WidgetMessageSessionThrottle,
    WidgetSessionCreationThrottle,
)

ERRORS = {
    code: OpenApiResponse(description=description)
    for code, description in {
        400: "Invalid input.",
        401: "Missing, invalid, expired or revoked Widget session.",
        404: "Widget unavailable (or invalid pagination page).",
        429: "Rate limited; Retry-After when available.",
    }.items()
}


@never_cache
@xframe_options_exempt
@require_safe
def frame(request, public_id):
    try:
        assistant = published_assistant(public_id)
        origins = normalize_origins(assistant.widget_allowed_origins)
    except (WidgetUnavailable, ValidationError):
        raise Http404("Widget unavailable.") from None
    config = {
        "public_id": str(assistant.public_id),
        "name": assistant.name,
        "greeting": assistant.widget_greeting,
        "primary_color": assistant.widget_primary_color,
    }
    policy = {
        "default-src": [CSP.NONE],
        "script-src": [CSP.SELF],
        "style-src": [CSP.SELF],
        "connect-src": [CSP.SELF],
        "img-src": [CSP.SELF],
        "object-src": [CSP.NONE],
        "base-uri": [CSP.NONE],
        "form-action": [CSP.SELF],
        "frame-ancestors": origins or [CSP.NONE],
    }
    # Use Django's native per-response CSP override, dynamically resolved per Assistant.
    return csp_override(policy)(
        lambda req: render(req, "widget/frame.html", {"widget_config": config})
    )(request)


@method_decorator(never_cache, name="dispatch")
class WidgetSessionView(generics.GenericAPIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [WidgetSessionCreationThrottle]
    serializer_class = WidgetSessionSerializer
    http_method_names = ["post", "options"]

    @extend_schema(
        request=None,
        responses={201: WidgetSessionSerializer, 404: ERRORS[404], 429: ERRORS[429]},
        auth=[],
    )
    def post(self, request, public_id):
        try:
            assistant = published_assistant(public_id)
            session, token = turns.start_visitor_session(assistant=assistant)
        except WidgetUnavailable:
            raise unavailable() from None
        return Response(
            WidgetSessionSerializer(
                {"token": token, "expires_at": session.expires_at}
            ).data,
            status=201,
            headers={"Cache-Control": "no-store"},
        )


@method_decorator(never_cache, name="dispatch")
class WidgetMessagesView(generics.GenericAPIView):
    authentication_classes = [WidgetSessionAuthentication]
    permission_classes = [HasWidgetSession]
    serializer_class = WidgetMessageSerializer
    http_method_names = ["get", "post", "head", "options"]

    def get_throttles(self):
        if self.request.method == "POST":
            return [
                cls()
                for cls in (
                    WidgetMessageSessionThrottle,
                    WidgetMessageIPThrottle,
                    WidgetMessageAssistantThrottle,
                )
            ]
        return []

    @extend_schema(
        responses={
            200: WidgetMessageSerializer(many=True),
            **{k: v for k, v in ERRORS.items() if k in (401, 404)},
        }
    )
    def get(self, request, public_id):
        page = self.paginate_queryset(request.auth.conversation.messages.order_by("id"))
        response = self.get_paginated_response(
            WidgetMessageSerializer(page, many=True).data
        )
        response["Cache-Control"] = "no-store"
        return response

    @extend_schema(
        request=WidgetQuestionSerializer,
        responses={
            201: WidgetTurnSerializer,
            **ERRORS,
            502: DomainErrorSerializer,
            503: DomainErrorSerializer,
        },
    )
    def post(self, request, public_id):
        serializer = WidgetQuestionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            user_message, assistant_message = turns.ask_as_visitor(
                session=request.auth, question=serializer.validated_data["content"]
            )
        except WidgetUnavailable:
            raise unavailable() from None
        except InvalidWidgetSession as error:
            raise session_failure(error) from None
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
            return Response(
                {"detail": detail, "code": code},
                status=status,
                headers={"Cache-Control": "no-store"},
            )
        status = (
            "insufficient_context"
            if not assistant_message.sources
            and assistant_message.content == INSUFFICIENT_CONTEXT_ANSWER
            else "answered"
        )
        return Response(
            {
                "status": status,
                "user_message": WidgetMessageSerializer(user_message).data,
                "assistant_message": WidgetMessageSerializer(assistant_message).data,
            },
            status=201,
            headers={"Cache-Control": "no-store"},
        )
