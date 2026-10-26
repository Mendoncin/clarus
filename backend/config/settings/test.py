import os

from .base import *  # noqa: F403

# Base loads .env; Celery reads this environment override ahead of settings.
# Remove it before the lazily configured app resolves the test broker.
os.environ.pop("CELERY_BROKER_URL", None)

SECRET_KEY = "django-insecure-test-only"

CELERY_BROKER_URL = "memory://"
CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True
