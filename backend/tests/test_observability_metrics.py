import io
import json
from datetime import timedelta

import pytest
from apps.documents.models import Document
from apps.documents.operational_backlog import snapshot
from config.observability import events
from config.observability.metrics import aggregate, validate_labels
from config.observability.query import reconstruct
from django.core.management import call_command
from django.utils import timezone

from .test_document_processing import attach
from .test_documents_api import tenants as tenant_fixture
from .test_indexing import chunk, ready

tenants = tenant_fixture
TASK = "apps.documents.tasks.index_document"


def event(name, **fields):
    payload = {
        "schema": events.SCHEMA,
        "ts": "2026-11-29T12:00:00+00:00",
        "event_id": events.new_id(),
        "level": "INFO",
        "event": name,
        "component": "provider" if name == "provider.call" else "celery",
        "outcome": "success",
        "service": "command",
        **fields,
    }
    assert events.validate_event(payload), payload
    return payload


def lines(*rows):
    return [json.dumps(row) + "\n" for row in rows]


def value(result, name, **labels):
    matches = [
        row
        for row in result["metrics"]
        if row["name"] == name
        and all(row["labels"].get(key) == val for key, val in labels.items())
    ]
    return matches[0]["value"] if matches else None


def provider(**fields):
    return event(
        "provider.call",
        **{
            "operation": "embedding",
            "model": "text-embedding-3-small",
            "call_id": events.new_id(),
            "duration_ms": 20,
            **fields,
        },
    )


def test_K01_K02_K04_exact_reported_unknown_retry_dedup():
    task_id = events.new_id()
    first = provider(usage_status="reported", prompt_tokens=17, total_tokens=17)
    second = provider(usage_status="unknown", outcome="failure")
    third = provider(usage_status="reported", prompt_tokens=19, total_tokens=19)
    records = [
        first,
        second,
        third,
        first,
        event(
            "task.retry",
            task_id=task_id,
            task_name=TASK,
            attempt=1,
            outcome="retry",
            duration_ms=5,
        ),
        event(
            "task.failed",
            task_id=task_id,
            task_name=TASK,
            attempt=2,
            outcome="failure",
            duration_ms=9,
        ),
    ]
    result = aggregate(lines(*records))
    assert value(result, "tokens_reported_total", kind="total_tokens") == 36
    assert value(result, "usage_unknown_calls_total", usage_status="unknown") == 1
    assert value(result, "task_outcomes_total", outcome="retry") == 1
    assert value(result, "task_outcomes_total", outcome="failed") == 1
    assert result["coverage"]["duplicates_detected"] == 1
    assert result["coverage"]["usage"]["by_status"] == {
        "reported": 2,
        "unknown": 1,
        "not_returned": 0,
        "invalid": 0,
    }
    assert result["coverage"]["usage"]["reported_fraction"] == 0.666667
    histograms = [
        row["value"] for row in result["metrics"] if row["name"] == "provider_duration"
    ]
    assert sum(row["count"] for row in histograms) == 3
    assert all(row["buckets"][-1]["count"] == row["count"] for row in histograms)
    assert aggregate(lines(*records)) == result
    assert aggregate([])["metrics"] == []


def test_K04_unknown_is_not_zero():
    result = aggregate(lines(provider(usage_status="unknown", outcome="failure")))
    assert value(result, "tokens_reported_total") is None
    assert value(result, "usage_unknown_calls_total") == 1
    assert result["coverage"]["usage"]["reported_fraction"] == 0


@pytest.mark.parametrize(
    "labels",
    [
        {"institution_id": "1"},
        {"request_id": "private"},
        {"task_id": "private"},
        {"scope": "private-unapproved"},
    ],
)
def test_K03_reject_unbounded_labels(labels):
    with pytest.raises(ValueError, match="invalid_metric_label"):
        validate_labels("throttle_denied_total", labels)


def test_K03_invalid_model_and_injected_label_are_not_output():
    bad = provider(
        usage_status="reported",
        prompt_tokens=10,
        total_tokens=10,
        model="PRIVATE_MODEL_MARKER",
    )
    injected = provider(usage_status="unknown")
    injected["labels"] = {"institution_id": "PRIVATE_ID_MARKER"}
    result = aggregate(lines(bad, injected))
    assert result["coverage"]["rejected_labels"] == 1
    assert result["coverage"]["invalid_lines"] == 1
    assert "PRIVATE_" not in json.dumps(result)
    assert result["metrics"] == []


def test_I04_I05_loss_truncation_conflicting_duplicate_gaps():
    task = events.new_id()
    start = event(
        "task.started", task_id=task, task_name=TASK, attempt=1, outcome="started"
    )
    changed = dict(start, outcome="failure")
    published = event(
        "task.published",
        task_id=events.new_id(),
        task_name=TASK,
        attempt=1,
        outcome="published",
    )
    result = aggregate(
        [
            *lines(start, changed, published),
            '{"schema":',
            "not json\n",
            '{"schema":"clarus.events/1","schema":"forged"}\n',
        ]
    )
    coverage = result["coverage"]
    assert coverage["lines_received"] == 6
    assert coverage["valid_lines"] == 3 and coverage["invalid_lines"] == 3
    assert coverage["conflicting_duplicates"] == 1
    assert coverage["inferable_gaps"]["started_without_terminal"] == 1
    assert coverage["inferable_gaps"]["published_without_start"] == 1
    assert coverage["collection_completeness"] == "unknown"


def test_M01_to_M10_and_command_stdout(monkeypatch):
    root = events.new_id()
    records = [
        event(
            "http.request",
            request_id=root,
            correlation_id=root,
            component="http",
            method="GET",
            route="api/^documents/$",
            status_code=200,
            duration_ms=42,
        ),
        event(
            "rag.turn",
            component="rag",
            channel="widget",
            outcome="no_candidates",
            duration_ms=100,
        ),
        event(
            "document.processing",
            component="documents",
            outcome="failure",
            failed_stage="extract",
            error_code="corrupted_file",
            duration_ms=20,
        ),
        event(
            "throttle.denied",
            component="throttle",
            outcome="throttled",
            scope="institution_ai",
        ),
        event(
            "task.started",
            task_id=events.new_id(),
            task_name=TASK,
            attempt=1,
            outcome="started",
            queue_delay_ms=6,
        ),
    ]
    output = io.StringIO()
    monkeypatch.setattr("sys.stdin", io.StringIO("".join(lines(*records))))
    call_command("operational_metrics", stdout=output)
    result = json.loads(output.getvalue())
    assert value(result, "http_requests_total", route="documents") == 1
    assert value(result, "http_duration")["sum_ms"] == 42
    assert value(result, "rag_turns_total", outcome="no_candidates") == 1
    assert value(result, "document_outcomes_total", stage="extract") == 1
    assert value(result, "throttle_denied_total") == 1
    assert value(result, "task_queue_delay")["count"] == 1
    assert len(output.getvalue().splitlines()) == 1


def test_query_reconstructs_worker_loss_from_request_only():
    root, task = events.new_id(), events.new_id()
    records = [
        event(
            "task.published",
            request_id=root,
            correlation_id=root,
            task_id=task,
            task_name=TASK,
            attempt=1,
        ),
        event(
            "task.failed",
            task_id=task,
            task_name=TASK,
            error_code="worker_lost",
            service="worker",
            outcome="failure",
        ),
        event(
            "task.failed", task_id=events.new_id(), task_name=TASK, outcome="failure"
        ),
    ]
    assert reconstruct(records, root) == records[:2]
    assert (
        value(
            aggregate(lines(*records), request_id=root),
            "task_outcomes_total",
            outcome="failed",
        )
        == 1
    )


@pytest.mark.django_db
def test_M11_readonly_generation_aware_snapshot(tenants):
    a, b = tenants
    pending, stale = a.documents[:2]
    attach(stale)
    now = timezone.now()
    Document.objects.filter(pk=stale.pk).update(
        updated_at=now - timedelta(days=1), processing_generation=2
    )
    indexed = ready(b.documents[0])
    chunk(indexed)
    ready(b.documents[1])
    before = list(Document.objects.order_by("pk").values())
    from django.db import connection

    def readonly(execute, sql, params, many, context):
        assert sql.lstrip().upper().startswith("SELECT"), "backlog attempted a write"
        return execute(sql, params, many, context)

    with connection.execute_wrapper(readonly):
        result = snapshot(observed_processing={(stale.pk, 1)}, now=now)
    counts = {row["labels"]["state"]: row["value"] for row in result["series"]}
    assert counts == {
        "pending_no_file": 1,
        "pending_with_file_no_start_observed": 1,
        "ready": 1,
        "ready_without_current_chunks": 1,
    }
    assert list(Document.objects.order_by("pk").values()) == before
    assert all(set(row["labels"]) == {"state"} for row in result["series"])
    for row in result["series"]:
        validate_labels(row["name"], row["labels"])
