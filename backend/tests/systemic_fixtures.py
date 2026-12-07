"""P1 composition fixtures; domain services remain real."""

import json
import logging
import os
import site
import struct
import subprocess
import sys
import time
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
from celery import Celery
from celery.contrib.testing.app import setup_default_app
from django.db import connection

from .systemic_guards import WORKERS
from .systemic_provider import CALLS
from .systemic_support import child_environment, preflight
from .test_documents_api import tenants as tenants_fixture

tenants = tenants_fixture


def poll(predicate, *, stage, worker=None, seconds=60):
    start = time.monotonic()
    last = None
    while time.monotonic() - start < seconds:
        last = predicate()
        if last:
            return last
        if worker and worker.process and worker.process.poll() is not None:
            raise AssertionError(
                f"ENV worker exited during {stage}: {worker.diagnostic()}"
            )
        time.sleep(0.1)
    raise AssertionError(
        f"TIMEOUT {stage}; elapsed={time.monotonic() - start:.2f}; last={last}; {worker.diagnostic() if worker else ''}"
    )


class Worker:
    def __init__(self, m, queue):
        self.m, self.queue, self.process, self.log = m, queue, None, None
        self.log_path = Path(m["root"]) / (queue + ".log")

    def start(self, *, extra_env=None):
        preflight()
        assert self.process is None
        env = dict(
            child_environment(),
            DB_NAME=connection.settings_dict["NAME"],
            BK023_QUEUE=self.queue,
        )
        env.update(extra_env or {})
        # Windows venv launchers can spawn a second PID. Launch the actual
        # interpreter and expose the existing dependencies explicitly.
        env["PYTHONPATH"] = os.pathsep.join(
            [str(Path(__file__).resolve().parents[1]), *site.getsitepackages()]
        )
        self.log = self.log_path.open("a", encoding="utf-8")
        self.process = subprocess.Popen(
            [sys._base_executable, "-m", "tests.systemic_worker"],
            cwd=Path(__file__).resolve().parents[1],
            env=env,
            stdout=self.log,
            stderr=subprocess.STDOUT,
        )
        WORKERS.add(self.process)
        from .systemic_support import record_owned_worker

        record_owned_worker(self.process, "tests.systemic_worker")
        assert self.process.pid != os.getpid()
        ready = Path(self.m["root"]) / f"worker-{self.queue}-{self.process.pid}.ready"
        self.wait_ready(ready)

    def wait_ready(self, ready):
        def published():
            try:
                payload = ready.read_text(encoding="utf-8")
            except (FileNotFoundError, PermissionError):
                return None
            # A readable empty file is invalid JSON, not transient unavailability.
            return (payload,)

        (payload,) = poll(published, stage="worker ready", worker=self)
        data = json.loads(payload)
        assert data["pid"] == self.process.pid
        assert data["queue"] == self.queue
        return data

    def stop(self):
        error = None
        try:
            if self.process is not None:
                import redis

                client = redis.Redis.from_url(
                    os.environ["BK023_BROKER"], socket_timeout=3
                )
                try:
                    if self.process.poll() is None:
                        poll(
                            lambda: client.hlen("unacked") == 0,
                            stage="ack before worker stop",
                            seconds=10,
                        )
                except Exception as failure:
                    error = failure
                finally:
                    client.close()
                    self.process.terminate()
                    try:
                        self.process.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        self.process.kill()
                        self.process.wait(timeout=10)
                    WORKERS.discard(self.process)
                    self.process = None
        finally:
            if self.log:
                self.log.close()
                self.log = None
        if error:
            raise error

    def diagnostic(self):
        import redis

        client = redis.Redis.from_url(os.environ["BK023_BROKER"], socket_timeout=3)
        try:
            queue = client.llen(self.queue)
        finally:
            client.close()
        return {
            "pid": self.process.pid if self.process else None,
            "exit": self.process.poll() if self.process else None,
            "queue": queue,
            "events": self.log_path.read_text(encoding="utf-8", errors="replace")[
                -16000:
            ]
            if self.log_path.exists()
            else "",
        }

    def rows(self):
        return [
            json.loads(line)
            for path in Path(self.m["root"]).glob("provider-*.jsonl")
            for line in path.read_text(encoding="utf-8").splitlines()
            if json.loads(line).get("queue") == self.queue
        ]


@pytest.fixture
def systemic(tenants, settings, monkeypatch, observed_events):
    m = preflight()
    CALLS.clear()
    queue = "bk023-" + uuid.uuid4().hex
    from apps.documents import rag, tasks  # noqa: F401

    captured, selected = [], []
    original_search, original_select = rag.search_chunks, rag._select_context

    def search(**kwargs):
        result = original_search(**kwargs)
        captured.append((kwargs, result))
        return result

    def select(*args, **kwargs):
        result = original_select(*args, **kwargs)
        selected.append(result)
        return result

    monkeypatch.setattr(rag, "search_chunks", search)
    monkeypatch.setattr(rag, "_select_context", select)
    for tenant in tenants:
        for index, assistant in enumerate(tenant.assistants):
            assistant.is_active = True
            assistant.widget_enabled = True
            assistant.widget_allowed_origins = ["https://synthetic.example"]
            assistant.system_prompt = f"PROMPT-{tenant.institution.slug}-{index}"
            assistant.save()
    app = Celery("bk023-publisher", set_as_current=False)
    app.config_from_object(settings, namespace="CELERY")
    app.conf.update(
        CELERY_BROKER_URL=os.environ["BK023_BROKER"],
        CELERY_TASK_ALWAYS_EAGER=False,
        CELERY_TASK_DEFAULT_QUEUE=queue,
        CELERY_WORKER_ENABLE_REMOTE_CONTROL=False,
    )
    worker = Worker(m, queue)
    with setup_default_app(app):
        app.set_current()
        app.set_default()
        app.loader.import_default_modules()
        app.autodiscover_tasks(force=True)
        app.finalize()
        # Celery Django fixup can reconfigure logging during loader bootstrap.
        logging.getLogger().addHandler(observed_events.handler)
        world = SimpleNamespace(
            a=tenants[0],
            b=tenants[1],
            worker=worker,
            app=app,
            captured=captured,
            selected=selected,
            calls=CALLS,
            events=observed_events,
            run=uuid.uuid4().hex,
        )
        try:
            yield world
        finally:
            # Stop the process even when assertions/preflight fail. Never stop outsiders.
            worker.stop()
            preflight()
            import redis

            client = redis.Redis.from_url(os.environ["BK023_BROKER"], socket_timeout=5)
            try:
                poll(
                    lambda: (
                        client.hlen("unacked") == 0
                        and client.zcard("unacked_index") == 0
                    ),
                    stage="broker acknowledgements",
                    seconds=10,
                )
                preflight()
                with app.connection_for_write() as broker:
                    broker.default_channel.queue_delete(queue)
                # Also handles a worker that failed before queue declaration.
                preflight()
                client.delete(
                    queue,
                    *(queue + "\x06\x16" + str(p) for p in (3, 6, 9)),
                    "_kombu.binding." + queue,
                )
                assert not list(client.scan_iter(match=queue + "*"))
                assert not client.exists("_kombu.binding." + queue)
            finally:
                client.close()
                app.close()


def upload(world, tenant, text, *, index=0, extension="txt", raw=None):
    from apps.documents.models import Document, DocumentFile
    from django.core.files.uploadedfile import SimpleUploadedFile

    created = tenant.api.post(
        "/api/documents/",
        {
            "name": f"Synthetic-{world.run}-{index}",
            "assistant": tenant.assistants[index].pk,
        },
        format="json",
    )
    assert created.status_code == 201, created.data
    doc = Document.objects.get(pk=created.data["id"])
    assert doc.status == "pending" and doc.institution_id == tenant.institution.pk
    assert doc.assistant_id == tenant.assistants[index].pk
    mime = {
        "txt": "text/plain",
        "pdf": "application/pdf",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    }[extension]
    payload = text.encode() if raw is None else raw
    response = tenant.api.post(
        f"/api/documents/{doc.pk}/file/",
        {
            "file": SimpleUploadedFile(
                "synthetic." + extension, payload, content_type=mime
            )
        },
        format="multipart",
    )
    assert response.status_code == 201, response.data
    file = DocumentFile.objects.get(document=doc)
    with file.file.open("rb") as blob:
        assert blob.read() == payload
    return doc


def indexed(world, doc, expected):
    from apps.documents.chunking import chunk_text

    from .systemic_provider import vector

    def ready():
        doc.refresh_from_db()
        return doc.status == "ready" and doc.chunks.exists()

    poll(ready, stage=f"document {doc.pk} index status", worker=world.worker)
    assert doc.processed_text == expected, (doc.processed_text, expected)
    rows = list(doc.chunks.order_by("position"))
    assert [r.position for r in rows] == list(range(len(rows)))
    assert [r.text for r in rows] == chunk_text(expected)
    for row in rows:
        assert row.institution_id == doc.institution_id, "CHUNK_INSTITUTION_MISMATCH"
        assert row.embedding_model == "text-embedding-3-small"
        # The Django adapter parses PostgreSQL shortest decimal text into
        # float64; compare canonical float32 bytes, the storage contract.
        assert struct.pack("1536f", *row.embedding) == struct.pack(
            "1536f", *vector(row.text)
        )
        assert len(row.embedding) == 1536
    if world.worker.process:
        calls = [
            r
            for r in world.worker.rows()
            if r["pid"] == world.worker.process.pid and r["kind"] == "embedding"
        ]
        assert all(any(row.text in call["input"] for call in calls) for row in rows)
        from config.observability.metrics import read_events

        def completed_events():
            events, coverage = read_events(
                world.worker.log_path.read_text(encoding="utf-8").splitlines()
            )
            matches = [
                e
                for e in events
                if e["event"] == "document.indexing"
                and e.get("document_id") == doc.pk
                and e.get("outcome") == "success"
            ]
            return events if matches else None

        events = poll(
            completed_events,
            stage=f"document {doc.pk} index terminal event",
            worker=world.worker,
        )
        processed = [
            e
            for e in events
            if e["event"] == "document.processing"
            and e.get("document_id") == doc.pk
            and e.get("outcome") == "success"
        ]
        assert processed and processed[-1]["institution_id"] == doc.institution_id
        assert {"extract", "normalize", "finalize"} <= set(
            processed[-1]["stage_durations_ms"]
        )
    return rows


def chat(tenant, *, index=0):
    response = tenant.member_api.post(
        "/api/conversations/", {"assistant": tenant.assistants[index].pk}, format="json"
    )
    assert response.status_code == 201, response.data
    return tenant.member_api, f"/api/conversations/{response.data['id']}/messages/"


def widget(tenant):
    from rest_framework.test import APIClient

    api = APIClient()
    base = f"/api/widget/{tenant.assistants[0].public_id}/"
    response = api.post(base + "sessions/", {}, format="json")
    assert response.status_code == 201, response.data
    api.credentials(HTTP_AUTHORIZATION=f"Widget {response.data['token']}")
    return api, base + "messages/"


def integration(tenant, *, identity="owner", metadata=None):
    from rest_framework.test import APIClient

    if not hasattr(tenant, "secret"):
        response = tenant.api.post(
            "/api/integrations/",
            {"name": "Synthetic", "assistant": tenant.assistants[0].pk},
            format="json",
        )
        assert response.status_code == 201, response.data
        tenant.integration_id = response.data["id"]
        base = f"/api/integrations/{tenant.integration_id}/"
        assert (
            tenant.api.patch(base, {"is_active": True}, format="json").status_code
            == 200
        )
        response = tenant.api.post(base + "credentials/", {}, format="json")
        assert response.status_code == 201, response.data
        tenant.secret = response.data["credential"]
    api = APIClient()
    api.credentials(HTTP_AUTHORIZATION=f"Integration {tenant.secret}")
    response = api.post(
        "/api/v2/integration/sessions/",
        {"external_user_id": identity, "metadata": metadata or {}},
        format="json",
    )
    assert response.status_code == 201, response.data
    api.credentials(HTTP_AUTHORIZATION=f"IntegrationSession {response.data['token']}")
    response = api.post("/api/v2/integration/conversations/", {}, format="json")
    assert response.status_code == 201, response.data
    return api, f"/api/v2/integration/conversations/{response.data['id']}/messages/"


def ask(world, channel, question, docs, *, forbidden=()):
    from apps.conversations.models import Message
    from apps.documents import rag

    api, url = channel
    before = len([c for c in world.calls if c["kind"] == "generation"])
    response = api.post(url, {"content": question}, format="json")
    assert response.status_code == 201, response.data
    data = response.data["assistant_message"]
    persisted = (
        Message.objects.get(public_id=data["id"])
        if hasattr(Message, "public_id")
        else Message.objects.get(pk=data["id"])
    )
    assert [s["document_name"] for s in persisted.sources] == [
        s["document_name"] for s in data["sources"]
    ]
    assert all("chunk_ids" not in source for source in data["sources"]), (
        "public API must preserve source redaction"
    )
    assert persisted.content == data["content"]
    user = persisted.conversation.messages.filter(role="user").last()
    assert user and user.content == question
    sources = persisted.sources
    selected_ids = {c.pk for c in world.selected[-1]}
    source_ids = {pk for s in sources for pk in s["chunk_ids"]}
    assert source_ids == selected_ids, "SOURCES_NOT_SELECTED"
    allowed_ids = {pk for doc in docs for pk in doc.chunks.values_list("pk", flat=True)}
    assert source_ids <= allowed_ids, "UNAUTHORIZED_SOURCE"
    assert {c.pk for c in world.captured[-1][1]} <= allowed_ids, (
        "UNAUTHORIZED_RETRIEVAL"
    )
    if docs:
        assert source_ids, "missing positive retrieval"
        params = [c for c in world.calls if c["kind"] == "generation"][-1]
        assert len([c for c in world.calls if c["kind"] == "generation"]) == before + 1
        assert "<documento" in params["input"] and "<pergunta>" in params["input"]
        assert "PROMPT-" in params["instructions"] and params["store"] is False
        for marker in forbidden:
            assert marker not in str(params), "UNAUTHORIZED_CONTEXT"
        assert persisted.content.startswith("Synthetic evidence:")
    else:
        assert persisted.content == rag.INSUFFICIENT_CONTEXT_ANSWER
        assert (
            not sources
            and len([c for c in world.calls if c["kind"] == "generation"]) == before
        )
    return persisted
