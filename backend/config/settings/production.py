import os

from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F403

SECRET_KEY = os.environ["DJANGO_SECRET_KEY"]

DEBUG = False

if not os.environ.get("MEDIA_ROOT"):
    raise ImproperlyConfigured("MEDIA_ROOT is required in production.")
MEDIA_ROOT = os.environ["MEDIA_ROOT"]

if not os.environ.get("CELERY_BROKER_URL", "").strip():
    raise ImproperlyConfigured("CELERY_BROKER_URL is required in production.")
CELERY_BROKER_URL = os.environ["CELERY_BROKER_URL"]

ALLOWED_HOSTS = [
    host.strip()
    for host in os.environ.get("DJANGO_ALLOWED_HOSTS", "").split(",")
    if host.strip()
]
