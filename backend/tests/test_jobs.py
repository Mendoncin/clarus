import os
import runpy
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import pytest
from config import celery_app
from config.jobs import RETRY_POLICY
from django.core.exceptions import ImproperlyConfigured
from kombu.exceptions import EncodeError

from .test_deploy_runtime import RUNTIME_ENV, STORAGE_ENV


@pytest.mark.parametrize(
    "broker_variable",
    ["CELERY_BROKER_URL", "CELERY_BROKER_READ_URL", "CELERY_BROKER_WRITE_URL"],
)
def test_ambient_broker_isolated_at_startup(broker_variable):
    # A fresh interpreter exercises config.__init__, .env loading and settings
    # initialization independently of pytest collection and earlier tests.
    environment = os.environ.copy()
    environment["DJANGO_SETTINGS_MODULE"] = "config.settings.test"
    environment[broker_variable] = "redis://localhost:6379/0"
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            """
import django
django.setup()
from config import celery_app
from config.tasks import ping
from django.conf import settings
from kombu.exceptions import EncodeError

assert celery_app.conf.broker_url == 'memory://'
assert celery_app.conf.broker_read_url == 'memory://'
assert celery_app.conf.broker_write_url == 'memory://'
with celery_app.connection_for_read() as connection:
    assert connection.transport.driver_type == 'memory'
with celery_app.connection_for_write() as connection:
    assert connection.transport.driver_type == 'memory'
settings.CELERY_TASK_ALWAYS_EAGER = False
ping.typing = False
try:
    ping.apply_async(args=[object()])
except EncodeError:
    pass
else:
    raise AssertionError('Non-JSON payload was accepted')
""",
        ],
        cwd=Path(__file__).resolve().parents[1],
        env=environment,
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_worker_registration():
    environment = os.environ.copy()
    environment["DJANGO_SETTINGS_MODULE"] = "config.settings.test"
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            """
import sys
import django
django.setup()
from config import celery_app

# Test collection in the parent must not provide registration as a side effect.
assert 'apps.documents.tasks' not in sys.modules
celery_app.loader.import_default_modules()
assert 'config.tasks.ping' in celery_app.tasks
assert 'apps.documents.tasks.process_document' in celery_app.tasks
assert 'apps.documents.tasks.index_document' in celery_app.tasks
assert celery_app.conf.broker_url == 'memory://'
""",
        ],
        cwd=Path(__file__).resolve().parents[1],
        env=environment,
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_configuration():
    conf = celery_app.conf
    assert conf.broker_url == "memory://"
    assert conf.task_serializer == "json"
    assert conf.accept_content == ["json"]
    assert conf.task_ignore_result is True
    assert conf.result_backend is None
    assert conf.task_acks_late is True
    assert conf.worker_prefetch_multiplier == 1
    assert conf.task_always_eager is True
    assert conf.task_eager_propagates is True
    assert conf.broker_connection_retry_on_startup is True


def test_ping_eager():
    from config.tasks import ping

    result = ping.delay()
    assert result.successful()
    assert result.result == "pong"


def test_publish_requires_json(settings, monkeypatch):
    from config.tasks import ping

    settings.CELERY_TASK_ALWAYS_EAGER = False
    assert celery_app.conf.broker_url == "memory://"
    assert celery_app.conf.task_always_eager is False
    # Disable signature checking so serialization, not argument validation, fails.
    monkeypatch.setattr(ping, "typing", False)
    with pytest.raises(EncodeError):
        ping.apply_async(args=[object()])


def test_retry_policy():
    assert RETRY_POLICY["max_retries"] == 3
    assert RETRY_POLICY["retry_backoff"] is True
    assert 0 < RETRY_POLICY["retry_backoff_max"] <= 300
    assert RETRY_POLICY["retry_jitter"] is True
    assert "autoretry_for" not in RETRY_POLICY


class TransientError(Exception):
    pass


class PermanentError(Exception):
    pass


@pytest.mark.parametrize(
    "error,failures,attempts",
    [
        (TransientError, 2, 3),
        (TransientError, 10, 4),
        (PermanentError, 10, 1),
        (RuntimeError, 10, 1),
    ],
)
def test_retry_execution(error, failures, attempts, settings):
    settings.CELERY_TASK_EAGER_PROPAGATES = False
    calls = []
    failure = error("original failure")

    @celery_app.task(
        name=f"tests.retry_{uuid4().hex}",
        shared=False,
        **RETRY_POLICY,
        autoretry_for=(TransientError,),
    )
    def operation():
        calls.append(1)
        if len(calls) <= failures:
            raise failure
        return "done"

    try:
        # Eager propagation otherwise raises Retry at the first retry. Disable
        # only for this test to exercise Celery's full eager retry loop.
        result = operation.apply(throw=False)
        if failures < attempts:
            assert result.get() == "done"
        else:
            with pytest.raises(error) as caught:
                result.get(propagate=True)
            assert caught.value is failure
            assert result.failed()
        assert len(calls) == attempts
    finally:
        celery_app.tasks.pop(operation.name)


def test_eager_failure_propagates():
    @celery_app.task(name=f"tests.failure_{uuid4().hex}", shared=False)
    def failure():
        raise RuntimeError("visible failure")

    try:
        with pytest.raises(RuntimeError, match="visible failure"):
            failure.delay()
    finally:
        celery_app.tasks.pop(failure.name)


@pytest.mark.parametrize("broker", [None, "", "   "])
def test_production_requires_broker(monkeypatch, production_http_env, broker):
    monkeypatch.setenv("DJANGO_SECRET_KEY", "test-only")
    monkeypatch.setenv("MEDIA_ROOT", "/private/media")
    if broker is None:
        monkeypatch.delenv("CELERY_BROKER_URL", raising=False)
    else:
        monkeypatch.setenv("CELERY_BROKER_URL", broker)
    with pytest.raises(ImproperlyConfigured, match="CELERY_BROKER_URL"):
        runpy.run_module("config.settings.production")


@pytest.mark.parametrize(
    "broker",
    [
        "rediss://publisher:synthetic-only@broker.example:6379/4",
        "  rediss://publisher:synthetic-only@broker.example:6379/4  ",
    ],
)
def test_production_uses_explicit_broker(broker, tmp_path):
    environment = os.environ.copy()
    environment.update(
        **STORAGE_ENV,
        DJANGO_SETTINGS_MODULE="config.settings.production",
        CLARUS_INSTITUTION_AI_RATE="100/hour",
        DJANGO_SECRET_KEY="test-only",
        MEDIA_ROOT=str(tmp_path),
        CELERY_BROKER_URL=broker,
        OPENAI_API_KEY="test-only",
        CACHE_URL=RUNTIME_ENV["CACHE_URL"],
        CLARUS_REDIS_CA_FILE=RUNTIME_ENV["CLARUS_REDIS_CA_FILE"],
        DJANGO_ALLOWED_HOSTS="clarus.example",
        CLARUS_PUBLIC_BASE_URL="https://clarus.example",
        # Keep local .env values from reintroducing read/write overrides.
        PYTHON_DOTENV_DISABLED="1",
        DB_NAME="configuration_only",
        DB_USER="configuration_only",
        DB_PASSWORD="configuration_only",
        DB_HOST="localhost",
        DB_PORT="5432",
    )
    environment.pop("CELERY_BROKER_READ_URL", None)
    environment.pop("CELERY_BROKER_WRITE_URL", None)
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            """
import os
import django
django.setup()
from django.conf import settings
from config import celery_app

expected = 'rediss://publisher:synthetic-only@broker.example:6379/4'
assert settings.SETTINGS_MODULE == 'config.settings.production'
assert settings.CELERY_BROKER_URL == expected
assert os.environ['CELERY_BROKER_URL'] == expected
assert celery_app.conf.broker_url == expected
assert celery_app.conf.broker_read_url == expected
assert celery_app.conf.broker_write_url == expected
""",
        ],
        cwd=Path(__file__).resolve().parents[1],
        env=environment,
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert result.returncode == 0, result.stdout + result.stderr
