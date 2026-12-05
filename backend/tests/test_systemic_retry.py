"""T08: Redis deliveries, Celery retries and ID/attempt/fencing evidence."""

import json

import pytest
import redis
from django.core.management import call_command

from .systemic_fixtures import ask, chat, indexed, poll, upload
from .systemic_fixtures import systemic as systemic_fixture
from .systemic_fixtures import tenants as tenants_fixture
from .systemic_p2_support import (
    TCPControl,
    assert_private,
    events,
    evidence,
    finished,
    release,
    root,
    rule,
    script,
    task_events,
    transport_rows,
    wait_file,
    worker_config,
)

systemic = systemic_fixture
tenants = tenants_fixture
pytestmark = [pytest.mark.integration, pytest.mark.django_db(transaction=True)]
TEXT = "prazo matricula " * 120 + "EVID-P2-RETRY"


def test_S40_real_retry_then_success(systemic):
    w = systemic
    script()
    gate = "S40-" + w.run
    script(w.worker.queue, rule("embedding", {"error": "timeout"}, {"gate": gate}))
    doc = upload(w, w.a, TEXT)
    w.worker.start(extra_env=worker_config(w))
    try:
        poll(
            lambda: (
                (root() / (gate + ".hit")).exists()
                or task_events(w, "index_document", "task.failed")
            ),
            stage="retry execution or terminal failure",
            worker=w.worker,
        )
        assert (root() / (gate + ".hit")).exists(), "RETRY_NOT_EXECUTED"
        assert len(task_events(w, "index_document", "task.retry")) == 1
        doc.refresh_from_db()
        assert doc.status == "ready" and not doc.chunks.exists(), (
            "PARTIAL_INDEX_AFTER_FAILURE"
        )
    finally:
        release(gate)
    finished(w, "index_document")
    starts = task_events(w, "index_document", "task.started")
    assert [e["attempt"] for e in starts] == [1, 2], "RETRY_NOT_EXECUTED"
    indexed(w, doc, TEXT)
    assert len({e["task_id"] for e in starts}) == 1
    assert len({e["correlation_id"] for e in starts}) == 1
    assert len(task_events(w, "index_document", "task.retry")) == 1
    assert not [
        e
        for e in task_events(w, "index_document", "task.publish_failed")
        if e.get("retry_status") == "publish_failed"
    ]
    domain = [e for e in events(w) if e["event"] == "document.indexing"]
    assert [e["outcome"] for e in domain] == ["retry", "success"]
    assert domain[0]["retry_status"] == "requested"
    assert (
        task_events(w, "index_document", "task.retry")[0]["retry_status"] == "published"
    )
    assert any(
        e.get("attempt") == 2 and e.get("retry_status") == "published"
        for e in task_events(w, "index_document", "task.published")
    )
    assert len(w.worker.rows()) == 2
    publications = transport_rows(w)
    assert any(
        e["kind"] == "after_publish" and e.get("retries") == 1 for e in publications
    )
    assert doc.processing_attempt == 1, (
        "Index retry must not allocate a processing claim"
    )
    ask(w, chat(w.a), "prazo matricula", [doc])
    evidence(
        "S40",
        task_attempts=[e["attempt"] for e in starts],
        same_task_id=True,
        chunks=doc.chunks.count(),
        outcomes=[e["outcome"] for e in domain],
    )


def test_S41_duplicate_processing_and_index_delivery(systemic):
    w = systemic
    script()
    doc = upload(w, w.a, TEXT)
    from apps.documents.tasks import index_document, process_document

    # The upload already published; introduce an equivalent message in real Redis.
    duplicate = process_document.delay(doc.pk, doc.file.pk, doc.processing_generation)
    with redis.Redis.from_url(w.app.conf.broker_url) as client:
        assert client.llen(w.worker.queue) == 2
    w.worker.start(extra_env=worker_config(w))
    indexed(w, doc, TEXT)
    finished(w, "process_document", 2)
    starts = task_events(w, "process_document", "task.started")
    assert len(starts) == 2 and duplicate.id in {e["task_id"] for e in starts}
    processing = [e for e in events(w) if e["event"] == "document.processing"]
    assert [e["outcome"] for e in processing] == ["success", "obsolete"], (
        "DUPLICATE_PROCESSING_NOT_FENCED"
    )
    before = len(task_events(w, "index_document", "task.started"))
    ids = {index_document.delay(doc.pk, doc.processing_attempt).id for _ in range(2)}
    finished(w, "index_document", before + 2)
    starts = task_events(w, "index_document", "task.started")
    assert ids <= {e["task_id"] for e in starts}
    rows = indexed(w, doc, TEXT)
    assert len(rows) == len({r.position for r in rows}), "DUPLICATE_CHUNKS"
    assert doc.processing_generation == 0 and doc.processing_attempt == 1
    assert len(starts) == 3
    ask(w, chat(w.a), "prazo matricula", [doc])


def test_S42_storage_retry_exhaustion(systemic):
    w = systemic
    script()
    doc = upload(w, w.a, TEXT)
    w.worker.start(extra_env=worker_config(w, storage_fail=True))
    finished(w, "process_document")
    starts = task_events(w, "process_document", "task.started")
    assert [e["attempt"] for e in starts] == [1, 2, 3, 4]
    assert len({e["task_id"] for e in starts}) == 1
    assert len(task_events(w, "process_document", "task.retry")) == 3
    assert len(task_events(w, "process_document", "task.failed")) == 1
    assert (
        len([e for e in transport_rows(w) if e["kind"] == "storage_read_failed"]) == 4
    )
    doc.refresh_from_db()
    assert doc.status == "failed" and doc.processing_error == "storage_unavailable"
    assert doc.processing_attempt == 4 and doc.processing_generation == 0
    assert not doc.chunks.exists() and not w.worker.rows()
    domain = [e for e in events(w) if e["event"] == "document.processing"]
    assert [e["outcome"] for e in domain] == ["retry", "retry", "retry", "failure"]
    assert domain[-1]["recovery"] == "reprocess"
    assert_private(w, "PRIVATE-STORAGE-EXCEPTION")


def test_S44_retry_republication_broker_failure_diagnostic(systemic):
    w = systemic
    script()
    gate = "S44-" + w.run
    script(w.worker.queue, rule("embedding", {"error": "timeout", "gate": gate}, {}))
    # Read from real Redis; only the worker's writer goes through this owned proxy.
    with TCPControl(upstream=w.worker.m["redis_port"]) as proxy:
        doc = upload(w, w.a, TEXT)
        with redis.Redis.from_url(w.app.conf.broker_url) as client:
            assert client.llen(w.worker.queue) == 1
        w.worker.start(
            extra_env=worker_config(
                w, port=proxy.port, write_url=f"redis://127.0.0.1:{proxy.port}/0"
            )
        )
        try:
            wait_file(gate + ".hit")
            assert len(task_events(w, "index_document", "task.started")) == 1
            # Successful processing->index publication traversed this very proxy.
            assert proxy.accepted.is_set() and proxy.bytes_forwarded > 0
            prior = transport_rows(w)
            assert any(
                e["kind"] == "after_publish"
                and e.get("task", "").endswith("index_document")
                and e["retries"] == 0
                for e in prior
            )
            proxy.stop()
        finally:
            release(gate)
        poll(
            lambda: any(
                e["kind"] == "postrun" and e.get("task", "").endswith("index_document")
                for e in transport_rows(w)
            ),
            stage="retry publication rejected",
            worker=w.worker,
        )
        publications = transport_rows(w)
        retries = [
            e
            for e in publications
            if e.get("task", "").endswith("index_document") and e.get("retries") == 1
        ]
        assert any(
            e["kind"] == "transport_error"
            and e["exception_type"] == "ConnectionRefusedError"
            for e in publications
        )
        assert any(e["kind"] == "before_publish" for e in retries), (
            "RETRY_PUBLICATION_NOT_REACHED"
        )
        assert not any(e["kind"] == "after_publish" for e in retries)
        states = [
            e["state"]
            for e in publications
            if e["kind"] == "postrun" and e.get("task", "").endswith("index_document")
        ]
        assert states == ["REJECTED"], "RETRY_FAILURE_NOT_REJECTED"
        starts = task_events(w, "index_document", "task.started")

        def original_acknowledged():
            with redis.Redis.from_url(w.app.conf.broker_url) as client:
                return not any(
                    json.loads(raw)[0]["headers"]["id"] == starts[0]["task_id"]
                    for raw in client.hgetall("unacked").values()
                )

        poll(
            original_acknowledged,
            stage="rejected original no longer unacked",
            worker=w.worker,
        )
        doc.refresh_from_db()
        assert doc.status == "ready" and not doc.chunks.exists()
        with redis.Redis.from_url(w.app.conf.broker_url) as client:
            pending = client.llen(w.worker.queue)
            assert pending == 0
        rows = events(w)
        domain = [e for e in rows if e["event"] == "document.indexing"]
        terminal = task_events(w, "index_document")
        assert len(starts) == 1
        assert domain[-1]["outcome"] == "retry" and domain[-1]["recovery"] == "retry"
        assert domain[-1]["retry_status"] == "requested"
        failures = [e for e in terminal if e["event"] == "task.publish_failed"]
        assert len(failures) == 1, "RETRY_PUBLICATION_EVENT_MISSING"
        failure = failures[0]
        assert (
            failure["retry_status"] == "publish_failed"
            and failure["task_state"] == "REJECTED"
        )
        assert failure["outcome"] == "rejected" and failure["recovery"] == "reindex"
        assert failure["task_id"] == starts[0]["task_id"] == retries[0]["id"]
        assert failure["attempt"] == 1
        assert failure["correlation_id"] == starts[0]["correlation_id"]
        assert failure["institution_id"] == w.a.institution.pk
        assert failure["document_id"] == doc.pk and doc.processed_text == TEXT
        assert not [e for e in terminal if e["event"] == "task.retry"]
        assert_private(w, TEXT, "PRIVATE-STORAGE-EXCEPTION")
        w.worker.stop()
    call_command("index_documents", document_id=doc.pk)
    indexed(w, doc, TEXT)
    ask(w, chat(w.a), "prazo matricula", [doc])
    evidence(
        "S44",
        classification="REMEDIATED_OBSERVABILITY",
        first_publication=True,
        initial_execution=True,
        retry_publish_attempted=True,
        retry_publish_confirmed=False,
        task_attempts=[e["attempt"] for e in starts],
        lifecycle=[e["event"] for e in terminal],
        document_outcome=domain[-1]["outcome"],
        document_recovery=domain[-1]["recovery"],
        pending=pending,
        recovered_by="index_documents",
        recovered_chunks=doc.chunks.count(),
        celery_state=[
            e["state"]
            for e in publications
            if e["kind"] == "postrun" and e["task"].endswith("index_document")
        ],
        original_acknowledged=True,
        failure_event=failure,
        limitation="No result backend; absence is bounded by terminal/queue evidence",
    )
