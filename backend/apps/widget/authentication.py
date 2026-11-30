import re

from django.contrib.auth.models import AnonymousUser
from drf_spectacular.extensions import OpenApiAuthenticationExtension
from rest_framework.authentication import BaseAuthentication, get_authorization_header
from rest_framework.exceptions import AuthenticationFailed, NotFound
from rest_framework.permissions import BasePermission

from apps.conversations.models import WidgetSession
from apps.conversations.widget_sessions import (
    InvalidWidgetSession,
    WidgetUnavailable,
    token_hash,
    validate_session,
)


def unavailable():
    return NotFound({"detail": "Widget unavailable.", "code": "widget_unavailable"})


def session_failure(error=None):
    code = error.code if error else "session_invalid"
    return AuthenticationFailed(
        {"detail": "Widget session ended or invalid.", "code": code}
    )


class WidgetSessionAuthentication(BaseAuthentication):
    def authenticate_header(self, request):
        return "Widget"

    def authenticate(self, request):
        match = re.fullmatch(
            rb"Widget ([A-Za-z0-9_-]{43})", get_authorization_header(request)
        )
        if match is None:
            raise session_failure()
        token = match[1].decode("ascii")
        try:
            session = WidgetSession.objects.select_related("assistant").get(
                token_hash=token_hash(token)
            )
        except WidgetSession.DoesNotExist:
            raise session_failure() from None
        try:
            validate_session(session, request.parser_context["kwargs"]["public_id"])
            conversation = session.conversation
            if (
                conversation.user_id is not None
                or conversation.assistant_id != session.assistant_id
                or conversation.institution_id != session.institution_id
            ):
                raise InvalidWidgetSession()
        except WidgetUnavailable:
            raise unavailable() from None
        except (
            InvalidWidgetSession,
            WidgetSession.conversation.RelatedObjectDoesNotExist,
        ) as error:
            raise session_failure(
                error if isinstance(error, InvalidWidgetSession) else None
            ) from None
        from config.observability.events import bind_http_institution

        bind_http_institution(session.institution_id)
        return AnonymousUser(), session


class HasWidgetSession(BasePermission):
    def has_permission(self, request, view):
        return isinstance(request.auth, WidgetSession)


class WidgetAuthenticationScheme(OpenApiAuthenticationExtension):
    target_class = WidgetSessionAuthentication
    name = "widgetAuth"

    def get_security_definition(self, auto_schema):
        return {
            "type": "apiKey",
            "in": "header",
            "name": "Authorization",
            "description": "Authorization: Widget <token>. Anonymous session credential; no cookies or institutional User token.",
        }
