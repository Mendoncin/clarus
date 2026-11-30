"""Phase B HTTP taxonomy, dependency failures, publishing and task lifecycles."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from config.observability import celery_signals as signals
from config.observability import events
from config.observability.jobs import publish
from config.observability.middleware import ObservabilityMiddleware
from django.http import HttpResponse
from django.test import RequestFactory

from .test_observability_foundation import MARKER


@pytest.mark.parametrize(
    "status,outcome",
    [
        (200, "success"),
        (201, "success"),
        (400, "client_error"),
        (404, "client_error"),
        (405, "client_error"),
        (401, "access_denied"),
        (403, "access_denied"),
        (409, "conflict"),
        (429, "throttled"),
        (502, "dependency_failed"),
        (503, "dependency_unavailable"),
        (500, "internal_error"),
    ],
)
def test_C01_C04_taxonomy(status, outcome, observed_events):
    response = ObservabilityMiddleware(lambda r: HttpResponse(status=status))(
        RequestFactory().get("/")
    )
    assert response.status_code == status
    rows = observed_events()
    rows = [row for row in rows if row["event"] == "http.request"]
    assert len(rows) == 1
    assert rows[0]["outcome"] == outcome
    assert rows[0]["level"] == (
        "WARNING" if status == 503 else "ERROR" if status >= 500 else "INFO"
    )


@pytest.mark.parametrize("kind", ["storage", "database", "cache"])
def test_C05_C08_dependency_exception(kind, observed_events):
    from django.db import DatabaseError

    error = {"storage": OSError, "database": DatabaseError, "cache": ConnectionError}[
        kind
    ](MARKER)
    if kind == "database":
        error.__cause__ = SimpleDatabaseError(MARKER)

    def fail(request):
        raise error

    with pytest.raises(type(error)):
        ObservabilityMiddleware(fail)(RequestFactory().get("/"))
    row = observed_events()[-1]
    assert row["status_code"] == 500
    if kind == "database":
        assert row["sqlstate"] == "23505"
    assert MARKER not in str(row)
    assert events.context() == {}


class SimpleDatabaseError(Exception):
    sqlstate = "23505"


def test_D04_publication_failure_one_useful_event(observed_events):
    task = SimpleNamespace(
        delay=Mock(side_effect=RuntimeError(MARKER)), name="tests.publish"
    )
    assert publish(task, 12, 23) is None
    rows = observed_events()
    assert len(rows) == 1
    assert rows[0]["event"] == "task.publish_failed"
    assert rows[0]["task_name"] == "tests.publish"
    assert MARKER not in str(rows)


def test_D01_D03_retry_success_failure_distinct(observed_events):
    request = SimpleNamespace(headers={}, retries=0, delivery_info={})
    task = SimpleNamespace(request=request, name="tests.lifecycle")
    identity = events.new_id()
    for attempt in range(4):
        request.retries = attempt
        signals.started(sender=task, task_id=identity)
        try:
            if attempt < 3:
                signals.retried(
                    sender=task, reason=SimpleNamespace(exc=TimeoutError(MARKER))
                )
            else:
                signals.failed(
                    sender=task, task_id=identity, exception=TimeoutError(MARKER)
                )
        finally:
            signals.finished(sender=task)
    rows = observed_events()
    assert [row["attempt"] for row in rows if row["event"] == "task.retry"] == [1, 2, 3]
    assert [row["attempt"] for row in rows if row["event"] == "task.failed"] == [4]
    assert not any(row["event"] == "task.succeeded" for row in rows)
    assert events.context() == {}


def test_C03_throttle_scope(observed_events, settings):
    from config.throttling import enforce_institution_ai_limit
    from rest_framework.exceptions import Throttled

    settings.CLARUS_INSTITUTION_AI_RATE = "1/min"
    enforce_institution_ai_limit(912)
    with pytest.raises(Throttled):
        enforce_institution_ai_limit(912)
    row = observed_events()[-1]
    assert row["event"] == "throttle.denied"
    assert row["scope"] == "institution_ai"
    assert row["institution_id"] == 912


def test_D06_parent_worker_lost_no_invented_context(observed_events):
    from billiard.exceptions import WorkerLostError

    request = SimpleNamespace()
    task = SimpleNamespace(name="apps.documents.tasks.index_document", request=request)
    task_id = events.new_id()
    signals.failed(sender=task, task_id=task_id, exception=WorkerLostError(MARKER))
    row = observed_events()[-1]
    assert row["service"] == "worker" and row["task_id"] == task_id
    assert row["error_code"] == "worker_lost"
    assert "correlation_id" not in row and "institution_id" not in row
    assert MARKER not in str(row)


def test_C05_composite_scopes_only_not_keys(observed_events):
    from config.observability.exceptions import exception_handler
    from config.observability.throttling import annotate_denial
    from rest_framework.exceptions import Throttled

    request = SimpleNamespace(_request=SimpleNamespace())
    annotate_denial(request, "widget_messages_session")
    annotate_denial(request, "widget_messages_ip")
    annotate_denial(request, MARKER)
    exception_handler(Throttled(), {"request": request, "view": SimpleNamespace()})
    rows = [row for row in observed_events() if row["event"] == "throttle.denied"]
    assert {row["scope"] for row in rows} == {
        "widget_messages_session",
        "widget_messages_ip",
    }
    assert request._request._clarus_throttle_recorded
    assert MARKER not in str(rows)


def test_D04_child_publication_failure_does_not_borrow_parent_id(observed_events):
    task = SimpleNamespace(
        delay=Mock(side_effect=RuntimeError(MARKER)),
        name="apps.documents.tasks.index_document",
    )
    with events.scoped_context(
        service="worker",
        task_id=events.new_id(),
        task_name="apps.documents.tasks.process_document",
        attempt=4,
    ):
        publish(task, 42, 9, document_id=42, processing_attempt=9)
    row = [row for row in observed_events() if row["event"] == "task.publish_failed"][
        -1
    ]
    assert "task_id" not in row
    assert row["task_name"] == task.name and row["attempt"] == 1
    assert row["document_id"] == 42 and row["processing_attempt"] == 9


def test_D04_published_document_identity_before_any_worker_start(observed_events):
    from celery import Celery
    from celery.contrib.testing.app import setup_default_app

    queue = "bk022-publication-" + events.new_id()
    app = Celery("bk022-publication", broker="memory://", set_as_current=False)
    app.conf.update(
        task_always_eager=False,
        task_default_queue=queue,
        task_default_exchange=queue,
        task_default_routing_key=queue,
    )

    @app.task(name="tests.bk022.publication", shared=False)
    def noop(*args):
        return None

    root = events.new_id()
    try:
        with (
            setup_default_app(app),
            events.scoped_context(service="web", request_id=root, correlation_id=root),
        ):
            result = publish(
                noop,
                42,
                77,
                3,
                document_id=42,
                document_file_id=77,
                processing_generation=3,
            )
            assert "document_id" not in events.context()
        row = [row for row in observed_events() if row["event"] == "task.published"][-1]
        assert row["task_id"] == result.id
        assert row["document_id"] == 42 and row["document_file_id"] == 77
        assert row["processing_generation"] == 3 and row["correlation_id"] == root
        assert not any(row["event"] == "task.started" for row in observed_events())
    finally:
        with app.connection_for_write() as connection:
            connection.default_channel.queue_delete(queue)
            connection.default_channel.exchange_delete(queue)
        app.close()
