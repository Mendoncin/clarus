"""D-17: intent, confirmation and rejection stay distinct and content-free."""

import json
from types import SimpleNamespace

import pytest
from celery.exceptions import Reject
from config.observability import celery_signals as signals
from config.observability import events, operations
from config.observability.metrics import aggregate
from kombu.exceptions import OperationalError


@pytest.mark.parametrize("published", [True, False])
def test_retry_evidence_and_terminal_cardinality(
    monkeypatch, observed_events, published
):
    identity, correlation = events.new_id(), events.new_id()
    request = SimpleNamespace(id=identity, retries=0)
    task = SimpleNamespace(
        name="apps.documents.tasks.index_document", request=request, max_retries=3
    )
    monkeypatch.setattr(
        "celery.current_task", SimpleNamespace(_get_current_object=lambda: task)
    )
    headers = {"id": identity, "retries": 1, "institution_id": 999}
    with events.scoped_context(
        service="worker",
        task_id=identity,
        task_name=task.name,
        correlation_id=correlation,
        attempt=1,
        institution_id=7,
        document_id=11,
        processing_attempt=1,
    ):
        assert operations.retry_pending(task.name)
        events.emit(
            "document.indexing",
            component="documents",
            outcome="retry",
            recovery="retry",
            duration_ms=1,
        )
        signals.before_publish(sender=task.name, headers=headers)
        assert "institution_id" not in headers
        if published:
            signals.after_publish(sender=task.name, headers=headers)
            signals.retried(
                sender=task, reason=SimpleNamespace(exc=TimeoutError("PRIVATE-PAYLOAD"))
            )
            signals.finished(sender=task, state="RETRY")
        else:
            signals.finished(
                sender=task,
                state="REJECTED",
                retval=Reject(OperationalError("PRIVATE-PAYLOAD"), requeue=False),
            )
    rows = observed_events()
    assert rows[0]["retry_status"] == "requested"
    failures = [r for r in rows if r["event"] == "task.publish_failed"]
    confirmations = [r for r in rows if r["event"] == "task.published"]
    assert len(failures) == int(not published) and len(confirmations) == int(published)
    assert all(r.get("institution_id", 7) == 7 for r in rows)
    assert all(r.get("correlation_id") == correlation for r in rows)
    assert all(r.get("task_id") == identity for r in rows)
    if published:
        assert (
            confirmations[0]["retry_status"] == "published"
            and confirmations[0]["attempt"] == 2
        )
    else:
        assert failures[0]["task_state"] == "REJECTED"
        assert failures[0]["retry_status"] == "publish_failed"
        assert failures[0]["recovery"] == "reindex" and failures[0]["attempt"] == 1
    assert not any(r["event"] in {"task.failed", "task.rejected"} for r in rows)
    assert "PRIVATE-PAYLOAD" not in observed_events.stream.getvalue()
    assert events.context() == {}
    assert not hasattr(request, "_clarus_retry_context")
    metrics = aggregate(observed_events.stream.getvalue().splitlines())
    assert metrics["coverage"]["invalid_lines"] == 0
    assert not {"task_id", "institution_id", "correlation_id"} & set(
        str(metrics).split()
    )


def test_unrelated_reject_is_not_retry_publish_failure(observed_events):
    task = SimpleNamespace(name="config.tasks.ping", request=SimpleNamespace())
    signals.finished(
        sender=task, state="REJECTED", retval=Reject(OperationalError("PRIVATE"))
    )
    assert observed_events() == []


def test_additive_fields_accept_historical_records_without_reinterpretation(
    observed_events,
):
    events.emit("task.retry", component="celery", outcome="retry")
    old = observed_events()[0]
    assert events.validate_event(old) and "retry_status" not in old
    events.emit(
        "task.retry",
        component="celery",
        outcome="retry",
        retry_status="published",
        task_state="RETRY",
    )
    new = observed_events()[-1]
    assert new["schema"] == old["schema"] == "clarus.events/1"
    assert events.validate_event(new)
    damaged = {**new, "retry_status": "PRIVATE-unbounded"}
    assert not events.validate_event(damaged)
    assert all("PRIVATE" not in json.dumps(r) for r in observed_events())
