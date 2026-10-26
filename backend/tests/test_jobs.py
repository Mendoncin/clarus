import runpy
from pathlib import Path
from uuid import uuid4

import pytest
from config import celery_app
from config.jobs import RETRY_POLICY
from django.core.exceptions import ImproperlyConfigured
from kombu.exceptions import EncodeError


def test_worker_registration():
    # Do not import ping here: exercise the same imports as worker startup.
    celery_app.loader.import_default_modules()
    assert "config.tasks.ping" in celery_app.tasks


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
def test_production_requires_broker(monkeypatch, broker):
    monkeypatch.setenv("DJANGO_SECRET_KEY", "test-only")
    monkeypatch.setenv("MEDIA_ROOT", "/private/media")
    if broker is None:
        monkeypatch.delenv("CELERY_BROKER_URL", raising=False)
    else:
        monkeypatch.setenv("CELERY_BROKER_URL", broker)
    with pytest.raises(ImproperlyConfigured, match="CELERY_BROKER_URL"):
        runpy.run_module("config.settings.production")


def test_production_uses_explicit_broker(monkeypatch):
    monkeypatch.setenv("DJANGO_SECRET_KEY", "test-only")
    monkeypatch.setenv("MEDIA_ROOT", str(Path("private-media").resolve()))
    monkeypatch.setenv("CELERY_BROKER_URL", "redis://broker.example:6379/4")
    config = runpy.run_module("config.settings.production")
    assert config["CELERY_BROKER_URL"] == "redis://broker.example:6379/4"
