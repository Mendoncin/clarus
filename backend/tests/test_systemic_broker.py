"""T06: real Redis transport faults, recovery and external watchdog."""

import json
import os
import site
import subprocess
import sys
import time
from pathlib import Path

import pytest
import redis
from django.core.cache import cache
from django.core.management import call_command
from django.db import connection

from .systemic_fixtures import ask, chat, indexed, upload
from .systemic_fixtures import systemic as systemic_fixture
from .systemic_fixtures import tenants as tenants_fixture
from .systemic_guards import WORKERS
from .systemic_p2_support import (
    TCPControl,
    events,
    evidence,
    finished,
    worker_config,
    write_broker,
)
from .systemic_support import child_environment

systemic = systemic_fixture
tenants = tenants_fixture
pytestmark = [pytest.mark.integration, pytest.mark.django_db(transaction=True)]
TEXT = "prazo matricula " * 100 + "EVID-P2-BROKER"


def failed_publish(w, doc):
    rows = [
        e
        for e in w.events()
        if e["event"] == "task.publish_failed" and e.get("document_id") == doc.pk
    ]
    assert rows and rows[-1]["error_code"] == "publish_failed", (
        "PUBLISH_FAILURE_EVENT_MISSING"
    )
    assert_publication_failure(rows, doc, w.a.institution.pk)
    doc.refresh_from_db()
    assert doc.status == "pending" and doc.file.file.size > 0
    assert doc.processing_attempt == 0 and not doc.chunks.exists()
    assert w.worker.process is None
    with redis.Redis.from_url(w.app.conf.broker_url) as client:
        assert client.llen(w.worker.queue) == 0
    return rows


def assert_publication_failure(rows, doc, institution_id):
    assert len(rows) == 1, "PUBLISH_FAILURE_EVENT_CARDINALITY"
    row = rows[0]
    assert (
        row["schema"] == "clarus.events/1"
        and row["component"] == "celery"
        and row["outcome"] == "failure"
        and row["error_code"] == "publish_failed"
        and row["task_name"] == "apps.documents.tasks.process_document"
        and row.get("task_id") is None
        and row["attempt"] == 1
        and row["institution_id"] == institution_id
        and row["document_id"] == doc.pk
        and row["processing_generation"] == doc.processing_generation
        and row["request_id"] == row["correlation_id"]
    ), "PUBLISH_FAILURE_EVENT_CONTRACT"


def test_S20_real_connection_refused(systemic):
    w = systemic
    started = time.monotonic()
    with TCPControl(refused=True) as fault, write_broker(w, fault.port):
        doc = upload(w, w.a, TEXT)
        rows = failed_publish(w, doc)
    evidence(
        "S20",
        http=201,
        elapsed=round(time.monotonic() - started, 3),
        document_status=doc.status,
        events=[e["event"] for e in rows],
        worker_absent=True,
        failure="real loopback ECONNREFUSED",
    )


def test_S21_silent_broker_external_watchdog(systemic):
    w = systemic
    response = w.a.api.post(
        "/api/documents/",
        {
            "name": "Synthetic S21",
            "assistant": w.a.assistants[0].pk,
        },
        format="json",
    )
    assert response.status_code == 201
    from apps.documents.models import Document

    doc = Document.objects.get(pk=response.data["id"])
    result = Path(w.worker.m["root"]) / ("S21-" + w.run + ".json")
    # Safety only: the transport must finish first. Includes existing nested
    # connection/publication retry intervals, not a production request SLA.
    deadline = 120
    with TCPControl(silent=True) as fault:
        env = dict(
            child_environment(),
            DB_NAME=connection.settings_dict["NAME"],
            BK023_QUEUE=w.worker.queue,
        )
        env["PYTHONPATH"] = os.pathsep.join(
            [str(Path(__file__).resolve().parents[1]), *site.getsitepackages()]
        )
        log_path = result.with_suffix(".log")
        with log_path.open("w", encoding="utf-8") as log:
            process = subprocess.Popen(
                [
                    sys._base_executable,
                    "-m",
                    "tests.systemic_p2_http",
                    str(fault.port),
                    str(w.a.admin.pk),
                    str(doc.pk),
                    str(result),
                ],
                cwd=Path(__file__).resolve().parents[1],
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
            WORKERS.add(process)
            reason = "completed"
            try:
                assert fault.accepted.wait(20), "ENV did not reach silent TCP listener"
                accepted = time.monotonic()
                assert fault.received.wait(5), "ENV Redis protocol bytes not received"
                assert process.poll() is None
                assert (
                    json.loads(Path(str(result) + ".started").read_text())["pid"]
                    == process.pid
                )
                # Independent supervisor waits on the OS process, never on a blocked IPC reply.
                try:
                    process.wait(
                        timeout=max(0.001, deadline - (time.monotonic() - accepted))
                    )
                except subprocess.TimeoutExpired:
                    reason = "external watchdog"
                    process.terminate()
                    process.wait(timeout=10)
                elapsed = time.monotonic() - accepted
                doc.refresh_from_db()
                assert doc.file.file.size > 0 and doc.status == "pending"
                assert not doc.chunks.exists() and doc.processing_attempt == 0
                outcome = json.loads(result.read_text()) if result.exists() else {}
                assert reason == "completed", "TRANSPORT_DID_NOT_BOUND_SILENT_BROKER"
                assert process.returncode == 0 and outcome.get("http") == 201
                assert outcome["app"] == "config.celery:app"
                assert outcome["transport_options"] == {
                    "socket_connect_timeout": 4.0,
                    "socket_timeout": 5.0,
                }
                from config.observability.metrics import read_events

                formatted, _ = read_events(
                    log_path.read_text(encoding="utf-8").splitlines()
                )
                failures = [
                    e
                    for e in formatted
                    if e["event"] == "task.publish_failed"
                    and e.get("document_id") == doc.pk
                ]
                assert failures, "SILENT_PUBLISH_EVENT_MISSING"
                assert_publication_failure(failures, doc, w.a.institution.pk)
                assert failures[0]["exception_type"] == "OperationalError"
                assert any(
                    e["event"] == "http.request"
                    and e.get("status_code") == 201
                    and e.get("request_id") == failures[0]["request_id"]
                    for e in formatted
                ), "SILENT_PUBLISH_HTTP_CORRELATION"
                classification = (
                    "CONFIRMED" if reason == "external watchdog" else "NOT REPRODUCED"
                )
                import celery
                import kombu

                evidence(
                    "S21",
                    classification="REMEDIATED"
                    if reason == "completed"
                    else classification,
                    accepted=True,
                    redis_handshake_bytes=fault.received_bytes,
                    seconds_observed=round(elapsed, 3),
                    safety_deadline_seconds=deadline,
                    termination=reason,
                    child_pid=process.pid,
                    child_exit=process.returncode,
                    http=outcome.get("http"),
                    status=doc.status,
                    file_committed=True,
                    chunks=0,
                    celery=celery.__version__,
                    kombu=kombu.__version__,
                    redis=redis.__version__,
                    transport_options=dict(w.app.conf.broker_transport_options),
                    publish_failed_observed=bool(failures),
                    recovery="POST /process/ after restoring broker",
                    note="finite observation; watchdog is not a product SLA",
                )
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=10)
                WORKERS.discard(process)


def test_S22_recover_via_process(systemic):
    w = systemic
    with TCPControl(refused=True) as fault, write_broker(w, fault.port):
        doc = upload(w, w.a, TEXT)
        failed_publish(w, doc)
    old_generation = doc.processing_generation
    response = w.a.api.post(f"/api/documents/{doc.pk}/process/", {}, format="json")
    assert response.status_code == 202
    with redis.Redis.from_url(w.app.conf.broker_url) as client:
        assert client.llen(w.worker.queue) == 1
    w.worker.start()
    rows = indexed(w, doc, TEXT)
    assert doc.processing_generation == old_generation + 1
    assert doc.processing_attempt == 1 and rows
    ask(w, chat(w.a), "prazo matricula", [doc])


def test_S23_publish_before_worker(systemic):
    w = systemic
    doc = upload(w, w.a, TEXT)
    assert w.worker.process is None
    with redis.Redis.from_url(w.app.conf.broker_url) as client:
        assert client.llen(w.worker.queue) == 1
    w.worker.start()
    indexed(w, doc, TEXT)
    finished(w, "index_document")
    assert (
        len(
            [
                e
                for e in events(w)
                if e["event"] == "task.started"
                and e["task_name"].endswith("process_document")
            ]
        )
        == 1
    )
    assert doc.processing_generation == 0 and doc.processing_attempt == 1


def test_S24_index_publish_transport_failure_and_reindex(systemic):
    w = systemic
    with TCPControl(refused=True) as fault:
        doc = upload(w, w.a, TEXT)
        w.worker.start(
            extra_env=worker_config(
                w, port=fault.port, write_url=f"redis://127.0.0.1:{fault.port}/0"
            )
        )
        finished(w, "process_document")
        rows = events(w)
        failures = [e for e in rows if e["event"] == "task.publish_failed"]
        assert len(failures) == 1
        assert failures[0]["task_name"].endswith("index_document")
        assert not [
            e
            for e in rows
            if e["event"] == "task.started"
            and e["task_name"].endswith("index_document")
        ]
        doc.refresh_from_db()
        assert doc.status == "ready" and doc.processed_text == TEXT
        assert doc.processing_attempt == 1 and not doc.chunks.exists()
        w.worker.stop()
    call_command("index_documents", document_id=doc.pk)
    indexed(w, doc, TEXT)
    ask(w, chat(w.a), "prazo matricula", [doc])


def test_S25_chat_with_broker_unavailable_cache_alive(systemic):
    w = systemic
    doc = upload(w, w.a, TEXT)
    w.worker.start()
    indexed(w, doc, TEXT)
    w.worker.stop()
    with TCPControl(refused=True) as fault, write_broker(w, fault.port):
        cache.set("p2-cache-alive", "yes")
        assert cache.get("p2-cache-alive") == "yes"
        before = len([e for e in w.events() if e["event"] == "task.published"])
        ask(w, chat(w.a), "prazo matricula", [doc])
        assert len([e for e in w.events() if e["event"] == "task.published"]) == before
