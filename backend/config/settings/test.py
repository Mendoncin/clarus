import os

from .base import *  # noqa: F403

# Base loads .env; Celery reads these environment overrides ahead of settings.
# Remove them before the lazily configured app resolves the test broker.
for broker_variable in (
    "CELERY_BROKER_URL",
    "CELERY_BROKER_READ_URL",
    "CELERY_BROKER_WRITE_URL",
):
    os.environ.pop(broker_variable, None)

SECRET_KEY = "django-insecure-test-only"

CELERY_BROKER_URL = "memory://"
CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True

API_DOCS_ENABLED = True

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "clarus-tests",
    }
}

MAILERS = {"default": {"BACKEND": "django.core.mail.backends.locmem.EmailBackend"}}
CLARUS_PUBLIC_BASE_URL = "https://clarus.example"
