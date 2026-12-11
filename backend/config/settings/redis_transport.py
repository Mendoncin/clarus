"""Validate the single-endpoint TLS configuration shared by both clients."""

import os
import re
import ssl
from urllib.parse import unquote, urlsplit

from django.core.exceptions import ImproperlyConfigured


def _identity(url, name):
    try:
        parts = urlsplit(url)
        port = parts.port
        user = unquote(parts.username or "", errors="strict")
        password = unquote(parts.password or "", errors="strict")
    except ValueError:
        raise ImproperlyConfigured(f"{name} is an invalid Redis URL.") from None
    if (
        not url.startswith("rediss://")
        or not parts.hostname
        or any(character.isspace() or ord(character) < 32 for character in url)
        or any(separator in url for separator in "?#;")
        or "%" in parts.hostname
        or not user.strip()
        or user == "default"
        or not password.strip()
        or port == 0
        or not re.fullmatch(r"(?:/[0-9]+)?", parts.path)
    ):
        raise ImproperlyConfigured(
            f"{name} requires one rediss:// endpoint with named ACL credentials "
            "and no URL options."
        )
    return (parts.hostname, port or 6379), user, password


def production_redis_tls(broker_url, cache_url):
    # Celery takes these values from the environment ahead of Django settings.
    for name in (
        "CELERY_BROKER_READ_URL",
        "CELERY_BROKER_WRITE_URL",
        "CELERY_RESULT_BACKEND",
    ):
        if os.environ.get(name):
            raise ImproperlyConfigured(f"{name} is unsupported in production.")

    broker, broker_user, broker_password = _identity(broker_url, "CELERY_BROKER_URL")
    cache, cache_user, cache_password = _identity(cache_url, "CACHE_URL")
    if (
        broker == cache
        or broker_user == cache_user
        or broker_password == cache_password
    ):
        raise ImproperlyConfigured(
            "CELERY_BROKER_URL and CACHE_URL require separate endpoints and credentials."
        )

    ca = os.environ.get("CLARUS_REDIS_CA_FILE", "")
    if not ca or not os.path.isabs(ca):
        raise ImproperlyConfigured("CLARUS_REDIS_CA_FILE requires an absolute CA path.")
    try:
        ssl.create_default_context(cafile=ca)
    except (OSError, ValueError):
        raise ImproperlyConfigured(
            "CLARUS_REDIS_CA_FILE must be a readable CA bundle."
        ) from None
    return {
        "ssl_ca_certs": ca,
        "ssl_cert_reqs": ssl.CERT_REQUIRED,
        "ssl_check_hostname": True,
    }
