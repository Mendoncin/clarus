"""BK-021 F05: explicit deployment knobs, without claiming a configured ingress."""

import runpy

import pytest

from .test_security_admin import startup


@pytest.mark.parametrize(
    "overrides,name",
    [
        ({"DJANGO_SECURE_SSL_REDIRECT": "invalid"}, "DJANGO_SECURE_SSL_REDIRECT"),
        ({"DJANGO_SECURE_HSTS_SECONDS": "-1"}, "DJANGO_SECURE_HSTS_SECONDS"),
        ({"DJANGO_SECURE_HSTS_SECONDS": "1.5"}, "DJANGO_SECURE_HSTS_SECONDS"),
        ({"CLARUS_TRUST_PROXY_SSL_HEADER": "maybe"}, "CLARUS_TRUST_PROXY_SSL_HEADER"),
    ],
)
def test_deployment_rejects_invalid_controls(overrides, name):
    result = startup("wsgi", **overrides)
    assert result.returncode != 0
    assert name in result.stderr


def test_deployment_security_controls_are_explicit(monkeypatch, tmp_path):
    values = {
        "DJANGO_SECRET_KEY": "synthetic-configuration-secret-" * 3,
        "MEDIA_ROOT": str(tmp_path),
        "CELERY_BROKER_URL": "redis://127.0.0.1:1/0",
        "CACHE_URL": "redis://127.0.0.1:1/1",
        "OPENAI_API_KEY": "synthetic",
        "CLARUS_INSTITUTION_AI_RATE": "7/hour",
        "DJANGO_SECURE_SSL_REDIRECT": "true",
        "DJANGO_SECURE_HSTS_SECONDS": "60",
        "DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS": "false",
        "DJANGO_SECURE_HSTS_PRELOAD": "false",
        "CLARUS_TRUST_PROXY_SSL_HEADER": "true",
        "DJANGO_CSRF_TRUSTED_ORIGINS": "https://clarus.example, https://portal.example",
    }
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    configured = runpy.run_module("config.settings.production")
    assert configured["SECURE_SSL_REDIRECT"] is True
    assert configured["SECURE_HSTS_SECONDS"] == 60
    assert configured["SECURE_PROXY_SSL_HEADER"] == ("HTTP_X_FORWARDED_PROTO", "https")
    assert configured["CSRF_TRUSTED_ORIGINS"] == [
        "https://clarus.example",
        "https://portal.example",
    ]
    for key in (
        "DJANGO_SECURE_SSL_REDIRECT",
        "DJANGO_SECURE_HSTS_SECONDS",
        "CLARUS_TRUST_PROXY_SSL_HEADER",
        "DJANGO_CSRF_TRUSTED_ORIGINS",
    ):
        monkeypatch.delenv(key)
    defaults = runpy.run_module("config.settings.production")
    assert defaults["SECURE_SSL_REDIRECT"] is False
    assert defaults["SECURE_HSTS_SECONDS"] == 0
    assert defaults["SECURE_PROXY_SSL_HEADER"] is None
    assert defaults["CSRF_TRUSTED_ORIGINS"] == []
