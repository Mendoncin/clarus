"""BK-021 F05: explicit deployment knobs, without claiming a configured ingress."""

import pytest

from .test_deploy_runtime import RUNTIME_ENV, run_python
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


def test_deployment_security_controls_are_explicit():
    configured = run_python(
        "-c",
        """
from config.settings import production as settings
assert settings.SECURE_SSL_REDIRECT is True
assert settings.SECURE_HSTS_SECONDS == 60
assert settings.SECURE_PROXY_SSL_HEADER == ("HTTP_X_FORWARDED_PROTO", "https")
assert settings.REST_FRAMEWORK["NUM_PROXIES"] == 1
assert settings.CSRF_TRUSTED_ORIGINS == ["https://clarus.example"]
""",
        **RUNTIME_ENV,
        DJANGO_SECURE_SSL_REDIRECT="true",
        DJANGO_SECURE_HSTS_SECONDS="60",
        CLARUS_TRUST_PROXY_SSL_HEADER="true",
        CLARUS_NUM_PROXIES="1",
        DJANGO_CSRF_TRUSTED_ORIGINS="https://clarus.example",
    )
    assert configured.returncode == 0, configured.stderr
    defaults = run_python(
        "-c",
        """
from config.settings import production as settings
assert settings.SECURE_SSL_REDIRECT is False
assert settings.SECURE_HSTS_SECONDS == 0
assert settings.SECURE_PROXY_SSL_HEADER is None
assert settings.CSRF_TRUSTED_ORIGINS == []
""",
        **RUNTIME_ENV,
    )
    assert defaults.returncode == 0, defaults.stderr
