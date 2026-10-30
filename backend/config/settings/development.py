import os

from .base import *  # noqa: F403

SECRET_KEY = os.getenv(
    "DJANGO_SECRET_KEY",
    "django-insecure-development-only",
)

DEBUG = True

ALLOWED_HOSTS = [
    "localhost",
    "127.0.0.1",
]


MAILERS = {
    "default": {
        "BACKEND": "django.core.mail.backends.console.EmailBackend",
    },
}

API_DOCS_ENABLED = True

# Explicit development-only opt-in; production always rejects HTTP origins.
CLARUS_WIDGET_ALLOW_HTTP_LOOPBACK = (
    os.getenv("CLARUS_WIDGET_ALLOW_HTTP_LOOPBACK") == "1"
)
