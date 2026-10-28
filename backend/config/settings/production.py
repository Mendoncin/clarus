import os

from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F403

SECRET_KEY = os.environ["DJANGO_SECRET_KEY"]

DEBUG = False

if not os.environ.get("MEDIA_ROOT"):
    raise ImproperlyConfigured("MEDIA_ROOT is required in production.")
MEDIA_ROOT = os.environ["MEDIA_ROOT"]

CELERY_BROKER_URL = os.environ.get("CELERY_BROKER_URL", "").strip()
if not CELERY_BROKER_URL:
    raise ImproperlyConfigured("CELERY_BROKER_URL is required in production.")
# Celery resolves this environment override ahead of the Django setting.
os.environ["CELERY_BROKER_URL"] = CELERY_BROKER_URL

OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "").strip()
if not OPENAI_API_KEY:
    raise ImproperlyConfigured("OPENAI_API_KEY is required in production.")

ALLOWED_HOSTS = [
    host.strip()
    for host in os.environ.get("DJANGO_ALLOWED_HOSTS", "").split(",")
    if host.strip()
]

CACHE_URL = os.environ.get("CACHE_URL", "").strip()
if not CACHE_URL:
    raise ImproperlyConfigured("CACHE_URL is required in production.")
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": CACHE_URL,
        "KEY_PREFIX": "clarus",
    }
}
API_DOCS_ENABLED = False
