from .base import *  # noqa: F403

SECRET_KEY = "django-insecure-test-only"

CELERY_BROKER_URL = "memory://"
CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True
