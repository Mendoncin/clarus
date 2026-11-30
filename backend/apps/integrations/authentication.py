import re

from django.contrib.auth.models import AnonymousUser
from drf_spectacular.extensions import OpenApiAuthenticationExtension
from rest_framework.authentication import BaseAuthentication, get_authorization_header
from rest_framework.exceptions import AuthenticationFailed, NotFound
from rest_framework.permissions import BasePermission

from .credentials import (
    IntegrationUnavailable,
    InvalidIntegrationCredential,
    InvalidIntegrationSession,
    authenticate_credential,
    digest,
    load_session,
)
from .models import IntegrationCredential, IntegrationSession


def unavailable():
    return NotFound(
        {"detail": "Integration unavailable.", "code": "integration_unavailable"}
    )


def credential_failure():
    return AuthenticationFailed(
        {
            "detail": "Invalid integration credential.",
            "code": "integration_credential_invalid",
        }
    )


def session_failure():
    return AuthenticationFailed(
        {
            "detail": "Invalid or ended integration session.",
            "code": "integration_session_invalid",
        }
    )


class IntegrationCredentialAuthentication(BaseAuthentication):
    def authenticate_header(self, request):
        return "Integration"

    def authenticate(self, request):
        match = re.fullmatch(
            rb"Integration ([A-Za-z0-9_-]{12})\.([A-Za-z0-9_-]{43})",
            get_authorization_header(request),
        )
        if match is None:
            raise credential_failure()
        try:
            credential = authenticate_credential(
                match[1].decode("ascii"), match[2].decode("ascii")
            )
        except InvalidIntegrationCredential:
            raise credential_failure() from None
        except IntegrationUnavailable:
            raise unavailable() from None
        from config.observability.events import bind_http_institution

        bind_http_institution(credential.integration.institution_id)
        return AnonymousUser(), credential


class IntegrationSessionAuthentication(BaseAuthentication):
    def authenticate_header(self, request):
        return "IntegrationSession"

    def authenticate(self, request):
        match = re.fullmatch(
            rb"IntegrationSession ([A-Za-z0-9_-]{43})",
            get_authorization_header(request),
        )
        if match is None:
            raise session_failure()
        try:
            session = load_session(token_hash=digest(match[1].decode("ascii")))
        except InvalidIntegrationSession:
            raise session_failure() from None
        except IntegrationUnavailable:
            raise unavailable() from None
        from config.observability.events import bind_http_institution

        bind_http_institution(session.institution_id)
        return AnonymousUser(), session


class HasIntegrationCredential(BasePermission):
    def has_permission(self, request, view):
        return isinstance(request.auth, IntegrationCredential)


class HasIntegrationSession(BasePermission):
    def has_permission(self, request, view):
        return isinstance(request.auth, IntegrationSession)


class IntegrationAuthenticationScheme(OpenApiAuthenticationExtension):
    target_class = IntegrationCredentialAuthentication
    name = "integrationAuth"

    def get_security_definition(self, auto_schema):
        return {
            "type": "apiKey",
            "in": "header",
            "name": "Authorization",
            "description": "Authorization: Integration <key_id>.<secret>. Server-side credential, accepted only for session exchange.",
        }


class IntegrationSessionAuthenticationScheme(OpenApiAuthenticationExtension):
    target_class = IntegrationSessionAuthentication
    name = "integrationSessionAuth"

    def get_security_definition(self, auto_schema):
        return {
            "type": "apiKey",
            "in": "header",
            "name": "Authorization",
            "description": "Authorization: IntegrationSession <token>. Short-lived opaque bearer session; no User RBAC.",
        }
