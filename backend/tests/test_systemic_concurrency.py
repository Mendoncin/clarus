"""T09: controlled interleavings, independent PostgreSQL connections, real RAG."""

import json
import os
import threading

import pytest
import redis
from django.db import connection

from .systemic_fixtures import ask, chat, indexed, poll, upload
from .systemic_fixtures import systemic as systemic_fixture
from .systemic_fixtures import tenants as tenants_fixture
from .systemic_p2_support import evidence, script, timeline
from .test_document_processing_concurrency import _join, _start

systemic = systemic_fixture
tenants = tenants_fixture
pytestmark = [pytest.mark.integration, pytest.mark.django_db(transaction=True)]
TEXT = "prazo matricula " * 120 + "EVID-P2-OLD"


def prepare(w):
    script()
    doc = upload(w, w.a, TEXT)
    w.worker.start()
    indexed(w, doc, TEXT)
    w.worker.stop()
    return doc


def test_S04_simultaneous_tenants(systemic, monkeypatch):
    from apps.conversations.models import Conversation
    from apps.documents import rag

    w = systemic
    script()
    # Both upload requests remain inside their real view until both publications arrive.
    from celery.signals import before_task_publish

    upload_barrier = threading.Barrier(2, timeout=15)
    publication_times = []

    def publish(sender=None, **kwargs):
        if sender.endswith("process_document"):
            publication_times.append(timeline())
            upload_barrier.wait()

    before_task_publish.connect(publish, weak=False)
    threads = []
    try:
        threads = [
            _start(lambda: upload(w, w.a, "prazo matricula " * 10 + "EVID-TENANT-A")),
            _start(lambda: upload(w, w.b, "prazo matricula " * 60 + "EVID-TENANT-B")),
        ]
        docs = [_join(t) for t in threads]
    finally:
        before_task_publish.disconnect(publish)
        for t in threads:
            t.thread.join(timeout=20)
            assert not t.thread.is_alive()
    assert len(publication_times) == 2 and not upload_barrier.broken
    w.worker.start()
    texts = [
        "prazo matricula " * 10 + "EVID-TENANT-A",
        "prazo matricula " * 60 + "EVID-TENANT-B",
    ]
    for doc, text in zip(docs, texts, strict=True):
        indexed(w, doc, text)
    # Unscoped potency: B wins for A's query.
    from apps.documents.models import Chunk
    from django.db.models import F
    from pgvector.django import CosineDistance

    from .systemic_provider import vector

    ranking = list(
        Chunk.objects.annotate(
            distance=CosineDistance("embedding", vector("prazo matricula"))
        )
        .annotate(score=1 - F("distance"))
        .order_by("distance", "pk")
    )
    assert ranking[0].document_id == docs[1].pk
    channels = [chat(w.a), chat(w.b)]
    gate = threading.Barrier(2, timeout=10)
    original = rag.generate_text
    snapshots = []

    def generate(**kwargs):
        snapshots.append(
            (kwargs["assistant"].institution_id, kwargs["input"], timeline())
        )
        gate.wait()
        return original(**kwargs)

    monkeypatch.setattr(rag, "generate_text", generate)

    def turn(channel):
        api, url = channel
        # Celery is not needed for the synchronous request; clients are independent.
        return api.post(url, {"content": "prazo matricula"}, format="json")

    threads = [_start(lambda c=c: turn(c)) for c in channels]
    try:
        responses = [_join(t) for t in threads]
    finally:
        for t in threads:
            t.thread.join(timeout=15)
            assert not t.thread.is_alive()
    assert all(r.status_code == 201 for r in responses)
    assert len(snapshots) == 2
    for tenant, doc, channel, own, forbidden in zip(
        (w.a, w.b),
        docs,
        channels,
        ("EVID-TENANT-A", "EVID-TENANT-B"),
        ("EVID-TENANT-B", "EVID-TENANT-A"),
        strict=True,
    ):
        conv = Conversation.objects.get(public_id=channel[1].split("/")[-3])
        assert (
            conv.institution_id == tenant.institution.pk and conv.user.role == "member"
        )
        from apps.accounts.models import User

        assert (
            conv.user_id
            == User.objects.get(institution=tenant.institution, role="member").pk
        )
        response_id = responses[0 if tenant is w.a else 1]["X-Request-ID"]
        trace = [e for e in w.events() if e.get("request_id") == response_id]
        assert any(e["event"] == "rag.turn" for e in trace)
        assert all(
            e.get("institution_id", tenant.institution.pk) == tenant.institution.pk
            for e in trace
        )
        assert all(e.get("correlation_id") == response_id for e in trace)
        message = conv.messages.get(role="assistant")
        assert own in message.content and forbidden not in message.content, (
            "CONCURRENT_TENANT_LEAK"
        )
        assert {s["document_id"] for s in message.sources} == {doc.pk}
        snapshot = next(
            text for inst, text, _ in snapshots if inst == tenant.institution.pk
        )
        assert own in snapshot and forbidden not in snapshot
        assert doc.institution_id == tenant.institution.pk
        assert all(c.institution_id == tenant.institution.pk for c in doc.chunks.all())
    assert responses[0]["X-Request-ID"] != responses[1]["X-Request-ID"]
    evidence(
        "S04",
        concurrent_upload_barrier=True,
        concurrent_generation_barrier=True,
        request_ids_distinct=True,
        unscoped_winner="B",
    )


def test_S16_retrieval_during_atomic_swap(systemic):
    from apps.documents import indexing
    from apps.documents.models import Document

    w = systemic
    doc = prepare(w)
    old_ids = set(doc.chunks.values_list("pk", flat=True))
    new_text = "prazo matricula " * 150 + "EVID-P2-NEW"
    # Reindex fixture changes READY source text; old committed index remains intact.
    Document.objects.filter(pk=doc.pk).update(processed_text=new_text)
    deleted, resume = threading.Event(), threading.Event()
    writer_pid = []
    schedule = []

    def swap():
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_backend_pid()")
            writer_pid.append(cursor.fetchone()[0])

        def observe(execute, sql, params, many, context):
            # Pause before INSERT, after QuerySet.delete() has returned. This also
            # distinguishes the outer swap transaction from ORM delete's own transaction.
            if sql.lstrip().startswith('INSERT INTO "documents_chunk"'):
                assert not doc.chunks.exists()
                schedule.append(("delete_completed_before_insert", timeline()))
                deleted.set()
                assert resume.wait(15), "ENV swap supervisor deadline"
            return execute(sql, params, many, context)

        with connection.execute_wrapper(observe):
            indexing.index_document(doc.pk, doc.processing_attempt)

    worker = _start(swap)
    try:
        assert deleted.wait(10), "SWAP_DELETE_NOT_REACHED"
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_backend_pid()")
            assert cursor.fetchone()[0] != writer_pid[0]
            cursor.execute(
                "SELECT state, xact_start IS NOT NULL FROM pg_stat_activity WHERE pid=%s",
                writer_pid,
            )
            state, active = cursor.fetchone()
        during = indexing.search_chunks(
            institution_id=doc.institution_id,
            assistant_id=doc.assistant_id,
            query="prazo matricula",
            limit=50,
        )
        schedule.append(("reader_during_swap", timeline()))
        assert {c.pk for c in during} == old_ids, "PARTIAL_SWAP_VISIBLE"
        assert all("EVID-P2-NEW" not in c.text for c in during)
        assert state == "idle in transaction" and active
    finally:
        resume.set()
        _join(worker)
    after = indexing.search_chunks(
        institution_id=doc.institution_id,
        assistant_id=doc.assistant_id,
        query="prazo matricula",
        limit=50,
    )
    assert {c.pk for c in after}.isdisjoint(old_ids)
    assert {c.pk for c in after} == set(doc.chunks.values_list("pk", flat=True))
    indexed(w, doc, new_text)
    evidence(
        "S16",
        schedule=schedule,
        independent_connections=True,
        writer_open_transaction=True,
        old_count=len(old_ids),
        new_count=len(after),
    )


def test_S17_reset_between_retrieval_and_generation(systemic, monkeypatch):
    from apps.conversations.models import Conversation
    from apps.documents import rag

    w = systemic
    doc = prepare(w)
    channel = chat(w.a)
    old_ids = set(doc.chunks.values_list("pk", flat=True))
    reached, resume = threading.Event(), threading.Event()
    original = rag.generate_text
    captured = {}
    schedule = []

    def generate(**kwargs):
        captured.update(kwargs)
        schedule.append(("context_captured", timeline()))
        reached.set()
        assert resume.wait(15), "ENV snapshot supervisor deadline"
        schedule.append(("generation_resumed", timeline()))
        return original(**kwargs)

    monkeypatch.setattr(rag, "generate_text", generate)
    channel[0].raise_request_exception = False
    worker = _start(
        lambda: channel[0].post(
            channel[1], {"content": "prazo matricula"}, format="json"
        )
    )
    try:
        assert reached.wait(10), "GENERATION_BOUNDARY_NOT_REACHED"
        assert w.selected[-1] and {c.pk for c in w.selected[-1]} <= old_ids
        assert "EVID-P2-OLD" in captured["input"]
        response = w.a.api.post(f"/api/documents/{doc.pk}/process/", {}, format="json")
        assert response.status_code == 202
        doc.refresh_from_db()
        assert doc.status == "pending" and doc.processing_generation == 1
        assert not doc.chunks.exists()
        schedule.append(("reset_committed", timeline()))
    finally:
        resume.set()
        response = _join(worker)
    assert response.status_code == 201, "SNAPSHOT_RESET_HTTP_FAILURE"
    conv = Conversation.objects.get(public_id=channel[1].split("/")[-3])
    message = conv.messages.get(role="assistant")
    assert "EVID-P2-OLD" in message.content
    assert {pk for s in message.sources for pk in s["chunk_ids"]} <= old_ids
    assert message.sources and message.sources[0]["document_id"] == doc.pk
    assert len(w.captured) == 1
    assert {pk for s in message.sources for pk in s["chunk_ids"]} == {
        c.pk for c in w.selected[-1]
    }
    calls = [c for c in w.calls if c["kind"] == "generation"]
    assert len(calls) == 1 and calls[0]["input"] == captured["input"], (
        "SNAPSHOT_NOT_PRESERVED"
    )
    assert doc.institution_id == conv.institution_id == w.a.institution.pk
    doc.refresh_from_db()
    assert doc.status == "pending" and not doc.chunks.exists()
    # Consume the reset's actual publication; return the pipeline to its legitimate state.
    w.worker.start()
    indexed(w, doc, TEXT)
    evidence(
        "S17",
        schedule=schedule,
        http=response.status_code,
        snapshot_preserved=True,
        historical_sources=True,
        final_status=doc.status,
    )


def test_S18_obsolete_processing_and_indexing_converge(systemic, monkeypatch):
    from apps.documents import indexing, processing
    from apps.documents.models import Document

    from .systemic_provider import Embeddings

    w = systemic
    doc = prepare(w)
    first_indexing, resume = threading.Event(), threading.Event()
    original = Embeddings.create
    blocked = []
    schedule = []

    def embedding(self, **kwargs):
        if threading.current_thread().name == blocked[0]:
            first_indexing.set()
            assert resume.wait(15), "ENV fencing supervisor deadline"
        return original(self, **kwargs)

    monkeypatch.setattr(Embeddings, "create", embedding)

    def old_index():
        blocked.append(threading.current_thread().name)
        indexing.index_document(doc.pk, doc.processing_attempt)

    worker = _start(old_index)
    try:
        assert first_indexing.wait(10)
        schedule.append(("old_index_snapshot", timeline()))
        old_generation, old_attempt = doc.processing_generation, doc.processing_attempt
        response = w.a.api.post(f"/api/documents/{doc.pk}/process/", {}, format="json")
        assert response.status_code == 202
        doc.refresh_from_db()
        assert doc.processing_generation == old_generation + 1
        # A separate concurrent real processing operation supersedes the old snapshot.
        contender = _start(
            lambda: processing.process_document(
                doc.pk, doc.file.pk, doc.processing_generation
            )
        )
        _join(contender)
        current = Document.objects.get(pk=doc.pk)
        assert (
            current.status == "ready" and current.processing_attempt == old_attempt + 1
        )
        schedule.append(("new_processing_finalized", timeline()))
        indexing.index_document(doc.pk, current.processing_attempt)
        current_ids = set(doc.chunks.values_list("pk", flat=True))
        assert current_ids
    finally:
        resume.set()
        _join(worker)
    assert set(doc.chunks.values_list("pk", flat=True)) == current_ids, (
        "OBSOLETE_INDEX_OVERWROTE_CURRENT"
    )
    assert any(
        e["event"] == "document.indexing"
        and e["outcome"] == "obsolete"
        and e.get("processing_attempt") == old_attempt
        for e in w.events()
    )
    # Capture both real queued IDs. An acknowledged duplicate index must leave
    # the current chunks untouched now that the managed index has completed.
    with redis.Redis.from_url(os.environ["BK023_BROKER"], socket_timeout=3) as broker:
        queued = {
            json.loads(payload)["headers"]["id"]
            for payload in broker.lrange(w.worker.queue, 0, -1)
        }
    assert len(queued) == 2
    offset = w.worker.log_path.stat().st_size
    w.worker.start()

    def terminal():
        events = set()
        for line in w.worker.log_path.read_bytes()[offset:].splitlines():
            if line.startswith(b"{") and line.endswith(b"}"):
                event = json.loads(line)
                if event["event"] == "task.succeeded":
                    events.add(event["task_id"])
        return queued <= events

    poll(
        terminal,
        stage="queued extraction and duplicate index acknowledged",
        worker=w.worker,
    )
    assert set(doc.chunks.values_list("pk", flat=True)) == current_ids
    assert not any(
        call["pid"] == w.worker.process.pid and call["kind"] == "embedding"
        for call in w.worker.rows()
    )
    w.worker.stop()
    indexed(w, doc, TEXT)
    assert doc.processing_generation == old_generation + 1
    assert doc.processing_attempt == old_attempt + 1
    ask(w, chat(w.a), "prazo matricula", [doc])
    evidence(
        "S18",
        schedule=schedule,
        generation=doc.processing_generation,
        processing_attempt=doc.processing_attempt,
        obsolete_index_fenced=True,
    )
