import io
import os
import ssl
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client, override_settings

BACKEND = Path(__file__).resolve().parents[1]
DATABASE_ENV = {
    "DB_NAME": "synthetic",
    "DB_USER": "synthetic",
    "DB_PASSWORD": "synthetic",
    "DB_HOST": "127.0.0.1",
    "DB_PORT": "1",
}


def _test_ca():
    if sys.platform == "win32":
        bundle = Path(_CA_DIRECTORY.name) / "platform-roots.pem"
        bundle.write_text(
            "".join(
                ssl.DER_cert_to_PEM_cert(certificate)
                for certificate, encoding, _ in ssl.enum_certificates("ROOT")
                if encoding == "x509_asn"
            ),
            encoding="ascii",
        )
        return str(bundle)
    return ssl.get_default_verify_paths().cafile or "/etc/ssl/certs/ca-certificates.crt"


_CA_DIRECTORY = tempfile.TemporaryDirectory()
STORAGE_ENV = {
    "CLARUS_DOCUMENT_STORAGE": "s3",
    "CLARUS_S3_BUCKET": "clarus-synthetic",
    "CLARUS_S3_REGION": "us-east-1",
    "CLARUS_S3_ENDPOINT": "https://storage.example.org",
    "CLARUS_S3_CREDENTIALS": "identity",
}
RUNTIME_ENV = {
    **STORAGE_ENV,
    "CACHE_URL": "rediss://throttle:synthetic-cache@cache.example:1/0",
    "CELERY_BROKER_URL": "rediss://producer:synthetic-broker@broker.example:1/0",
    "CLARUS_REDIS_CA_FILE": _test_ca(),
    "OPENAI_API_KEY": "synthetic-no-network",
    "CLARUS_INSTITUTION_AI_RATE": "10/hour",
    "DJANGO_ALLOWED_HOSTS": "clarus.example",
    "CLARUS_PUBLIC_BASE_URL": "https://clarus.example",
}


def run_python(*args, **overrides):
    env = {
        "PATH": os.environ["PATH"],
        "PYTHON_DOTENV_DISABLED": "1",
        "DJANGO_SECRET_KEY": "synthetic-production-settings-only-" * 3,
        **DATABASE_ENV,
        **overrides,
    }
    return subprocess.run(
        [sys.executable, *args],
        cwd=BACKEND,
        env={name: value for name, value in env.items() if value is not None},
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )


@override_settings(ALLOWED_HOSTS=["clarus.example"], SECURE_SSL_REDIRECT=True)
def test_health_ignores_host_only_on_the_exact_safe_route():
    site = Client(HTTP_HOST="clarus.example", enforce_csrf_checks=True)
    probe = Client(HTTP_HOST="arbitrary-probe.invalid", enforce_csrf_checks=True)
    get = probe.get("/health/")
    head = Client(HTTP_HOST="10.23.45.67:8000").head("/health/")
    assert get.status_code == head.status_code == 200
    assert get.json() == {"status": "ok"}
    assert head.content == b""
    for response, host in (
        (get, "arbitrary-probe.invalid"),
        (head, "10.23.45.67:8000"),
    ):
        assert "Location" not in response.headers
        assert host.encode() not in response.content
        assert all(host not in value for value in response.headers.values())

    denied = site.post("/health/")
    assert denied.status_code == 405
    assert denied["Allow"] == "GET, HEAD"
    assert probe.post("/health/").status_code == 400
    for path in ("/health", "/health/extra", "/api/me/", "/"):
        assert probe.get(path).status_code == 400

    assert site.get("/health/").status_code == 200
    assert site.get("/api/me/")["Location"] == "https://clarus.example/api/me/"
    assert site.get("/%2fhealth/").status_code == 301


def test_production_without_process_role_requires_runtime_services():
    code = "import config.wsgi; from django.conf import settings; assert not settings.DEBUG"
    assert run_python("-c", code, **RUNTIME_ENV).returncode == 0
    for name in RUNTIME_ENV:
        result = run_python("-c", code, **(RUNTIME_ENV | {name: None}))
        assert result.returncode != 0
        assert name in result.stderr


@pytest.mark.parametrize("role", ["", "unknown-role"])
def test_unknown_process_role_fails_closed(role):
    result = run_python(
        "-c", "import config.wsgi", CLARUS_PROCESS_ROLE=role, **RUNTIME_ENV
    )
    assert result.returncode != 0
    assert "Unsupported CLARUS_PROCESS_ROLE" in result.stderr


def test_migrate_checks_without_broker_cache_media_or_ai():
    result = run_python("manage.py", "check", CLARUS_PROCESS_ROLE="migrate")
    assert result.returncode == 0, result.stderr
    for name in (*DATABASE_ENV, "DJANGO_SECRET_KEY"):
        result = run_python(
            "manage.py", "check", CLARUS_PROCESS_ROLE="migrate", **{name: None}
        )
        assert result.returncode != 0
        assert name in result.stderr


@pytest.mark.parametrize(
    "argv",
    [
        ("-c", "import config.wsgi"),
        ("-c", "import config.asgi"),
        ("-m", "celery", "-A", "config", "worker", "--pool=solo"),
        (
            "-c",
            "from config import celery_app; celery_app.send_task('config.tasks.ping')",
        ),
        ("-c", "from config.tasks import ping; ping.delay()"),
    ],
)
def test_migrate_rejects_runtime_startup_and_publication(argv):
    result = run_python(*argv, CLARUS_PROCESS_ROLE="migrate")
    assert result.returncode != 0
    assert "Runtime is disabled for CLARUS_PROCESS_ROLE=migrate" in result.stderr


def test_readiness_probe_timeout_and_diagnostics_are_sanitized(tmp_path):
    fake_config = tmp_path / "config"
    fake_config.mkdir()
    (fake_config / "__init__.py").touch()
    (fake_config / "readiness.py").write_text(
        "import sys, time\n"
        "print('SYNTHETIC-PRIVATE', flush=True)\n"
        "print('redis://name:SYNTHETIC-PRIVATE@host/0', file=sys.stderr, flush=True)\n"
        "if sys.argv[1] == 'cache': time.sleep(10)\n"
        "sys.exit({'vector': 2, 'migrations': 2, 'broker': 1}.get(sys.argv[1], 0))\n",
        encoding="utf-8",
    )
    output, errors = io.StringIO(), io.StringIO()
    start = time.monotonic()
    with (
        override_settings(BASE_DIR=tmp_path),
        pytest.raises(CommandError, match="Readiness failed"),
    ):
        call_command("readiness", timeout=1, stdout=output, stderr=errors)
    assert time.monotonic() - start < 5
    assert output.getvalue().splitlines() == [
        "postgresql: ok",
        "vector: missing_extension",
        "migrations: pending_migrations",
        "cache: timeout",
        "broker: unavailable_or_probe_failed",
    ]
    assert errors.getvalue() == ""


@pytest.mark.parametrize(
    "overrides, expected",
    [
        (
            {"CELERY_BROKER_URL": "redis://user:SECRET_MARKER@broker.example/0"},
            "CELERY_BROKER_URL",
        ),
        ({"CACHE_URL": "redis://user:SECRET_MARKER@cache.example/0"}, "CACHE_URL"),
        (
            {
                "CELERY_BROKER_URL": "rediss://user:SECRET_MARKER@broker.example/0?ssl_cert_reqs=none"
            },
            "CELERY_BROKER_URL",
        ),
        (
            {
                "CACHE_URL": "rediss://user:SECRET_MARKER@cache.example/0?ssl_check_hostname=false"
            },
            "CACHE_URL",
        ),
        ({"CACHE_URL": "rediss://user:@cache.example/0"}, "CACHE_URL"),
        ({"CACHE_URL": "rediss://default:SECRET_MARKER@cache.example/0"}, "CACHE_URL"),
        (
            {"CACHE_URL": "rediss://throttle:synthetic-cache@broker.example:1/1"},
            "separate endpoints",
        ),
        (
            {"CACHE_URL": "rediss://producer:synthetic-cache@cache.example:1/0"},
            "separate endpoints",
        ),
        (
            {"CACHE_URL": "rediss://throttle:synthetic-broker@cache.example:1/0"},
            "separate endpoints",
        ),
        (
            {
                "CELERY_BROKER_URL": "rediss://user:SECRET_MARKER@broker.example/0;redis://elsewhere"
            },
            "CELERY_BROKER_URL",
        ),
        (
            {"CELERY_BROKER_WRITE_URL": "redis://user:SECRET_MARKER@elsewhere"},
            "CELERY_BROKER_WRITE_URL",
        ),
        (
            {"CELERY_BROKER_READ_URL": "redis://user:SECRET_MARKER@elsewhere"},
            "CELERY_BROKER_READ_URL",
        ),
        (
            {"CELERY_RESULT_BACKEND": "redis://user:SECRET_MARKER@elsewhere"},
            "CELERY_RESULT_BACKEND",
        ),
        ({"CLARUS_REDIS_CA_FILE": "/synthetic/missing/ca.pem"}, "CLARUS_REDIS_CA_FILE"),
    ],
)
def test_production_rejects_insecure_redis_configuration(overrides, expected):
    result = run_python(
        "manage.py",
        "check",
        DJANGO_SETTINGS_MODULE="config.settings.production",
        **(RUNTIME_ENV | overrides),
    )
    assert result.returncode != 0 and expected in result.stderr
    assert "SECRET_MARKER" not in result.stderr
