import os
from threading import Event
from uuid import uuid4

import pytest
from celery import Celery
from celery.contrib.testing.app import setup_default_app
from celery.contrib.testing.worker import start_worker
from celery.signals import task_failure, task_success
from django.conf import settings
from kombu import Exchange, Queue


@pytest.fixture
def integration_app(monkeypatch):
    broker = os.environ.get("CLARUS_INTEGRATION_BROKER_URL", "").strip()
    if not broker:
        pytest.skip("CLARUS_INTEGRATION_BROKER_URL is not configured")
    assert broker.startswith(("redis://", "rediss://")), "Redis broker required"
    # Restore overrides at teardown; only the dedicated variable selects Redis.
    for variable in (
        "CELERY_BROKER_URL",
        "CELERY_BROKER_READ_URL",
        "CELERY_BROKER_WRITE_URL",
    ):
        monkeypatch.delenv(variable, raising=False)

    # Isolate settings, connections and task bindings from the production app.
    app = Celery("integration", set_as_current=False)
    app.config_from_object(settings, namespace="CELERY")
    namespace = f"clarus-integration-{uuid4().hex}"
    exchange = Exchange(namespace, type="direct")
    queue = Queue(namespace, exchange=exchange, routing_key=namespace)
    app.conf.update(
        CELERY_BROKER_URL=broker,
        CELERY_TASK_ALWAYS_EAGER=False,
        CELERY_TASK_DEFAULT_QUEUE=namespace,
        CELERY_TASK_DEFAULT_EXCHANGE=namespace,
        CELERY_TASK_DEFAULT_ROUTING_KEY=namespace,
        CELERY_TASK_QUEUES=(queue,),
        # Signals suffice for this test; avoid creating remote-control bindings.
        CELERY_WORKER_ENABLE_REMOTE_CONTROL=False,
        CELERY_WORKER_HIJACK_ROOT_LOGGER=False,
    )
    try:
        assert app.conf.broker_url == broker
        assert app.conf.broker_read_url == broker
        assert app.conf.broker_write_url == broker
        yield app
    finally:
        app.close()


@pytest.fixture
def integration_queue(integration_app):
    app = integration_app
    # Keep the declaring channel alive: Redis queue deletion needs its binding
    # metadata to remove the corresponding Kombu binding set member.
    with app.connection_for_write() as connection:
        queue = app.amqp.queues[app.conf.task_default_queue](connection.default_channel)
        try:
            queue.declare()
            yield queue
        finally:
            # Fixture teardown reports cleanup errors separately from test failures.
            # Attempt exchange cleanup even if queue deletion fails.
            try:
                queue.delete()
            finally:
                queue.exchange.delete()


def test_integration_broker_precedence(monkeypatch, request):
    monkeypatch.setenv("CELERY_BROKER_URL", "redis://127.0.0.1:6379/3")
    monkeypatch.setenv("CELERY_BROKER_READ_URL", "redis://127.0.0.1:6379/4")
    monkeypatch.setenv("CELERY_BROKER_WRITE_URL", "redis://127.0.0.1:6379/5")
    monkeypatch.setenv("CLARUS_INTEGRATION_BROKER_URL", "redis://127.0.0.1:6379/15")
    app = request.getfixturevalue("integration_app")
    assert app.conf.broker_url == "redis://127.0.0.1:6379/15"
    assert app.conf.broker_read_url == "redis://127.0.0.1:6379/15"
    assert app.conf.broker_write_url == "redis://127.0.0.1:6379/15"
    # Construct connections without opening sockets, checking publish and consume.
    with app.connection_for_write() as connection:
        assert connection.virtual_host == "15"
    with app.connection_for_read() as connection:
        assert connection.virtual_host == "15"


@pytest.mark.integration
def test_redis_worker_execution_and_failure(integration_app, integration_queue):
    app = integration_app
    completed, failed = Event(), Event()
    values, errors = [], []

    @app.task(name=f"tests.integration_failure_{uuid4().hex}", shared=False)
    def failure():
        raise ValueError("integration failure")

    def on_success(sender=None, result=None, **kwargs):
        if sender is ping:
            values.append(result)
            completed.set()

    def on_failure(sender=None, exception=None, **kwargs):
        if sender is failure:
            errors.append(exception)
            failed.set()

    with setup_default_app(app):
        app.loader.import_default_modules()
        ping = app.tasks["config.tasks.ping"]
        failure = app.tasks[failure.name]
        task_success.connect(on_success, weak=False)
        task_failure.connect(on_failure, weak=False)
        try:
            assert app.conf.task_always_eager is False
            assert app.conf.result_backend is None
            with start_worker(app, pool="solo", perform_ping_check=False):
                ping.delay()
                assert completed.wait(15), "Worker did not execute ping"
                assert values == ["pong"]
                failure.delay()
                assert failed.wait(15), "Worker did not signal failure"
                assert isinstance(errors[0], ValueError)
                assert str(errors[0]) == "integration failure"
        finally:
            task_success.disconnect(on_success)
            task_failure.disconnect(on_failure)
