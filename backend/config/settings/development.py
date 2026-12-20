import os

from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F403
from .document_storage import document_storages

if os.getenv("CLARUS_DOCUMENT_STORAGE", "filesystem") != "filesystem":
    raise ImproperlyConfigured("Development requires filesystem storage.")
STORAGES = document_storages(STORAGES)  # noqa: F405

SECRET_KEY = os.getenv(
    "DJANGO_SECRET_KEY",
    "django-insecure-development-only",
)

DEBUG = True

ALLOWED_HOSTS = [
    "localhost",
    "127.0.0.1",
]


# Invitations use the configured SMTP backend; no console token logging.

API_DOCS_ENABLED = True

# Explicit development-only opt-in; production always rejects HTTP origins.
CLARUS_WIDGET_ALLOW_HTTP_LOOPBACK = (
    os.getenv("CLARUS_WIDGET_ALLOW_HTTP_LOOPBACK") == "1"
)
