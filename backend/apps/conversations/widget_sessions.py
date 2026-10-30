"""Anonymous authorization boundary; credentials never represent institutional Users."""

import hashlib
import re

from django.utils import timezone

from apps.assistants.models import Assistant


class WidgetUnavailable(Exception):
    pass


class InvalidWidgetSession(Exception):
    def __init__(self, code="session_invalid"):
        self.code = code
        super().__init__(code)


def token_hash(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def valid_token(token):
    return (
        isinstance(token, str) and re.fullmatch(r"[A-Za-z0-9_-]{43}", token) is not None
    )


def published_assistant(public_id):
    try:
        return Assistant.objects.select_related("institution").get(
            public_id=public_id,
            is_active=True,
            widget_enabled=True,
            institution__is_active=True,
        )
    except Assistant.DoesNotExist:
        raise WidgetUnavailable from None


def validate_session(session, public_id=None):
    if session.revoked_at is not None:
        raise InvalidWidgetSession()
    if session.expires_at <= timezone.now():
        raise InvalidWidgetSession("session_expired")
    assistant = published_assistant(session.assistant.public_id)
    if public_id is not None and assistant.public_id != public_id:
        raise WidgetUnavailable()
    if assistant.institution_id != session.institution_id:
        raise InvalidWidgetSession()
    return assistant
