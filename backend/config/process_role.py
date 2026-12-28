import os

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


def process_role():
    role = os.environ.get("CLARUS_PROCESS_ROLE")
    if role not in (None, "migrate"):
        raise ImproperlyConfigured("Unsupported CLARUS_PROCESS_ROLE.")
    return role


def require_runtime():
    if (
        process_role() == "migrate"
        or getattr(settings, "CLARUS_PROCESS_ROLE", None) == "migrate"
    ):
        raise ImproperlyConfigured(
            "Runtime is disabled for CLARUS_PROCESS_ROLE=migrate."
        )
