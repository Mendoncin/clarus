"""HTTP and process-role settings shared with the disposable Compose stack."""

import os

from django.core.exceptions import ImproperlyConfigured

from config.rates import positive_rate

from .base import BASE_DIR, CLARUS_PROCESS_ROLE, NUM_PROXIES
from .base import STORAGES as BASE_STORAGES
from .document_storage import document_storages
from .production_http import allowed_hosts, csrf_origins, public_origin


def _deployment_bool(name):
    value = os.environ.get(name, "false").lower()
    if value not in {"0", "1", "true", "false"}:
        raise ImproperlyConfigured(f"{name} must be true or false.")
    return value in {"1", "true"}


def production_settings(*, local=False):
    SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "").strip()
    if (
        not SECRET_KEY
        or SECRET_KEY.startswith("django-insecure-")
        or SECRET_KEY.lower() in {"change-me", "changeme"}
    ):
        raise ImproperlyConfigured(
            "DJANGO_SECRET_KEY must be an explicit production secret."
        )

    if os.environ.get("DJANGO_DEBUG", "false").lower() not in {"0", "false"}:
        raise ImproperlyConfigured("DJANGO_DEBUG must be false in production.")

    DEBUG = False

    if CLARUS_PROCESS_ROLE == "migrate":
        for _name in ("DB_NAME", "DB_USER", "DB_PASSWORD", "DB_HOST", "DB_PORT"):
            if not os.environ[_name].strip():
                raise ImproperlyConfigured(f"{_name} is required for migrations.")
        CELERY_BROKER_URL = None
        OPENAI_API_KEY = ""
        CACHES = {"default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}}
    else:
        STORAGES = document_storages(BASE_STORAGES, production=not local)
        if "document_objects" not in STORAGES and not os.environ.get("MEDIA_ROOT"):
            raise ImproperlyConfigured("MEDIA_ROOT is required in production.")
        MEDIA_ROOT = os.environ.get("MEDIA_ROOT") or BASE_DIR.parent / "media"

        CELERY_BROKER_URL = os.environ.get("CELERY_BROKER_URL", "").strip()
        if not CELERY_BROKER_URL:
            raise ImproperlyConfigured("CELERY_BROKER_URL is required in production.")

        OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "").strip()
        if not OPENAI_API_KEY:
            raise ImproperlyConfigured("OPENAI_API_KEY is required in production.")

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
        CLARUS_INSTITUTION_AI_REQUIRED = True
        CLARUS_INSTITUTION_AI_RATE = positive_rate(
            os.environ.get("CLARUS_INSTITUTION_AI_RATE"),
            name="CLARUS_INSTITUTION_AI_RATE",
            required=True,
        )
        ALLOWED_HOSTS = allowed_hosts(os.environ.get("DJANGO_ALLOWED_HOSTS", ""))
        CLARUS_PUBLIC_BASE_URL = public_origin(
            os.environ.get("CLARUS_PUBLIC_BASE_URL", ""), ALLOWED_HOSTS
        )
        CSRF_TRUSTED_ORIGINS = csrf_origins(
            os.environ.get("DJANGO_CSRF_TRUSTED_ORIGINS", ""), CLARUS_PUBLIC_BASE_URL
        )

    API_DOCS_ENABLED = False

    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    CSRF_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_AGE = 12 * 60 * 60
    STATIC_ROOT = os.environ.get("STATIC_ROOT") or BASE_DIR.parent / "staticfiles"

    # Explicit deployment controls: these do not provision TLS or a trusted proxy.
    SECURE_SSL_REDIRECT = _deployment_bool("DJANGO_SECURE_SSL_REDIRECT")
    try:
        SECURE_HSTS_SECONDS = int(os.environ.get("DJANGO_SECURE_HSTS_SECONDS", "0"))
    except ValueError as error:
        raise ImproperlyConfigured(
            "DJANGO_SECURE_HSTS_SECONDS must be non-negative."
        ) from error
    if SECURE_HSTS_SECONDS < 0:
        raise ImproperlyConfigured("DJANGO_SECURE_HSTS_SECONDS must be non-negative.")
    SECURE_HSTS_INCLUDE_SUBDOMAINS = _deployment_bool(
        "DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS"
    )
    SECURE_HSTS_PRELOAD = _deployment_bool("DJANGO_SECURE_HSTS_PRELOAD")
    USE_X_FORWARDED_HOST = False
    USE_X_FORWARDED_PORT = False
    for _name in (
        "DJANGO_USE_X_FORWARDED_HOST",
        "DJANGO_USE_X_FORWARDED_PORT",
        "USE_X_FORWARDED_HOST",
        "USE_X_FORWARDED_PORT",
    ):
        if _deployment_bool(_name):
            raise ImproperlyConfigured(f"{_name} must be false in production.")

    _trust_scheme = _deployment_bool("CLARUS_TRUST_PROXY_SSL_HEADER")
    if _trust_scheme != (NUM_PROXIES > 0):
        raise ImproperlyConfigured(
            "CLARUS_TRUST_PROXY_SSL_HEADER must be true exactly when "
            "CLARUS_NUM_PROXIES is positive."
        )
    SECURE_PROXY_SSL_HEADER = (
        ("HTTP_X_FORWARDED_PROTO", "https") if _trust_scheme else None
    )
    return {name: value for name, value in locals().items() if name.isupper()}
