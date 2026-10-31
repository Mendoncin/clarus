"""Opaque machine credentials. No identity or credential values are logged here."""

import hashlib
import hmac
import re
import secrets

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import Integration, IntegrationCredential, IntegrationSession


class IntegrationUnavailable(Exception):
    pass


class InvalidIntegrationCredential(Exception):
    pass


class InvalidIntegrationSession(Exception):
    pass


class CredentialCapacity(Exception):
    pass


def digest(value):
    return hashlib.sha256(value.encode("ascii")).hexdigest()


def require_available(integration):
    if (
        not integration.is_active
        or not integration.assistant.is_active
        or not integration.institution.is_active
    ):
        raise IntegrationUnavailable()
    if integration.assistant.institution_id != integration.institution_id:
        raise IntegrationUnavailable()


def validate_credential(credential):
    if credential.revoked_at is not None:
        raise InvalidIntegrationCredential()
    require_available(credential.integration)


def authenticate_credential(key_id, secret):
    credential = (
        IntegrationCredential.objects.select_related(
            "integration__assistant", "integration__institution"
        )
        .filter(key_id=key_id)
        .first()
    )
    # Perform the same digest comparison even when the key does not exist.
    matches = hmac.compare_digest(
        digest(secret), credential.secret_hash if credential else "0" * 64
    )
    if not matches or credential is None:
        raise InvalidIntegrationCredential()
    validate_credential(credential)
    return credential


def create_credential(integration):
    secret = secrets.token_urlsafe(32)
    with transaction.atomic():
        Integration.objects.select_for_update().get(pk=integration.pk)
        if (
            IntegrationCredential.objects.filter(
                integration=integration, revoked_at__isnull=True
            ).count()
            >= 2
        ):
            raise CredentialCapacity()
        credential = IntegrationCredential.objects.create(
            integration=integration,
            key_id=secrets.token_urlsafe(9),
            secret_hash=digest(secret),
        )
    return credential, f"{credential.key_id}.{secret}"


def revoke_credential(credential, *, revoke_sessions=False):
    with transaction.atomic():
        # Serialize exchange, creation and revocation on the same parent.
        Integration.objects.select_for_update().get(pk=credential.integration_id)
        now = timezone.now()
        IntegrationCredential.objects.filter(
            pk=credential.pk, revoked_at__isnull=True
        ).update(revoked_at=now)
        if revoke_sessions:
            IntegrationSession.objects.filter(
                credential=credential, revoked_at__isnull=True
            ).update(revoked_at=now)
        credential.refresh_from_db()
    return credential


def issue_session(*, credential, external_user_id, metadata):
    token = secrets.token_urlsafe(32)
    with transaction.atomic():
        integration = Integration.objects.select_for_update().get(
            pk=credential.integration_id
        )
        credential = IntegrationCredential.objects.get(
            pk=credential.pk, integration=integration
        )
        credential.integration = integration
        validate_credential(credential)
        session = IntegrationSession.objects.create(
            institution_id=integration.institution_id,
            assistant_id=integration.assistant_id,
            integration=integration,
            credential=credential,
            external_user_id=external_user_id,
            metadata=metadata,
            token_hash=digest(token),
            expires_at=timezone.now() + settings.CLARUS_INTEGRATION_SESSION_TTL,
        )
    return session, token


def validate_session(session):
    if session.revoked_at is not None or session.expires_at <= timezone.now():
        raise InvalidIntegrationSession()
    if (
        session.institution_id != session.integration.institution_id
        or session.assistant_id != session.integration.assistant_id
        or session.credential.integration_id != session.integration_id
        or not isinstance(session.external_user_id, str)
        or re.fullmatch(r"[A-Za-z0-9._:@-]{1,128}", session.external_user_id) is None
    ):
        raise InvalidIntegrationSession()
    # A normally revoked issuing credential deliberately does not end its sessions.
    require_available(session.integration)


def load_session(**lookup):
    try:
        session = IntegrationSession.objects.select_related(
            "integration__assistant", "integration__institution", "credential"
        ).get(**lookup)
    except IntegrationSession.DoesNotExist:
        raise InvalidIntegrationSession() from None
    validate_session(session)
    return session
