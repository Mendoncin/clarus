"""Actual HTTP -> Redis -> subprocess -> processing -> indexing -> 4 attempts."""

import json
import logging
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from apps.documents import tasks  # registers shared tasks before app-state isolation
from apps.documents.models import Document
from celery import Celery
from celery.contrib.testing.app import setup_default_app
from config.observability import events
from config.observability.metrics import aggregate, read_events
from config.observability.query import reconstruct
from config.tasks import ping  # noqa: F401
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection, connections

from .test_documents_api import tenants as tenant_fixture

tenants = tenant_fixture
MARKER = "BK022_PRIVATE_X01_SENTINEL"
pytestmark = [pytest.mark.integration, pytest.mark.django_db(transaction=True)]


def test_X01_request_id_only_real_redis_worker(
    tenants, settings, tmp_path, observed_events
):
    broker = os.environ.get("CLARUS_INTEGRATION_BROKER_URL")
    if not broker:
        pytest.skip("Dedicated disposable Redis required")
    a, b = tenants
    document_a, document_b = a.documents[0], b.documents[0]
    queue = "bk022-x01-" + events.new_id()
    app = Celery("bk022-x01-publisher", set_as_current=False)
    app.config_from_object(settings, namespace="CELERY")
    app.conf.update(
        CELERY_BROKER_URL=broker,
        CELERY_TASK_ALWAYS_EAGER=False,
        CELERY_TASK_DEFAULT_QUEUE=queue,
        CELERY_TASK_DEFAULT_EXCHANGE=queue,
        CELERY_TASK_DEFAULT_ROUTING_KEY=queue,
        CELERY_WORKER_ENABLE_REMOTE_CONTROL=False,
    )
    child_env = dict(
        os.environ,
        DB_NAME=connection.settings_dict["NAME"],
        MEDIA_ROOT=str(settings.MEDIA_ROOT),
        OPENAI_API_KEY="fake-x01-only",
        CLARUS_BK022_QUEUE=queue,
        CLARUS_INTEGRATION_BROKER_URL=broker,
    )
    worker_log = tmp_path / "worker.jsonl"
    stopped, b_ready = threading.Event(), threading.Event()
    b_statuses, b_request_ids, b_errors = [], [], []

    def other_institution():
        try:
            response = b.api.post(
                f"/api/documents/{document_b.pk}/file/",
                {
                    "file": SimpleUploadedFile(
                        "synthetic-b.txt",
                        b"Synthetic Institution B",
                        content_type="text/plain",
                    )
                },
                format="multipart",
            )
            b_statuses.append(response.status_code)
            b_request_ids.append(response["X-Request-ID"])
            b_ready.set()
            while not stopped.wait(0.75):
                response = b.api.get("/api/documents/")
                b_statuses.append(response.status_code)
                b_request_ids.append(response["X-Request-ID"])
        except Exception as error:
            b_errors.append(type(error).__name__)
            b_ready.set()
        finally:
            connections.close_all()

    with setup_default_app(app):
        app.set_current()
        app.set_default()
        app.loader.import_default_modules()
        app.autodiscover_tasks(force=True)
        app.finalize()
        logging.getLogger().addHandler(observed_events.handler)
        assert not app.conf.task_always_eager
        with worker_log.open("w", encoding="utf-8") as stderr:
            worker = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "celery",
                    "-A",
                    "tests.observability_x01_worker:app",
                    "worker",
                    "-P",
                    "solo",
                    "-Q",
                    queue,
                    "--without-gossip",
                    "--without-mingle",
                    "--without-heartbeat",
                    "--loglevel",
                    "INFO",
                ],
                cwd=Path(__file__).resolve().parents[1],
                env=child_env,
                stdout=subprocess.DEVNULL,
                stderr=stderr,
            )
            thread = threading.Thread(target=other_institution, daemon=True)
            try:
                thread.start()
                assert b_ready.wait(15) and not b_errors
                response = a.api.post(
                    f"/api/documents/{document_a.pk}/file/",
                    {
                        "file": SimpleUploadedFile(
                            MARKER + ".txt",
                            ((MARKER + " ") * 6000).encode(),
                            content_type="text/plain",
                        )
                    },
                    format="multipart",
                    HTTP_X_REQUEST_ID=events.new_id(),
                    HTTP_X_INSTITUTION_ID=str(b.institution.pk),
                    HTTP_X_PRIVATE=MARKER,
                )
                assert response.status_code == 201
                request_id = response["X-Request-ID"]  # sole input to reconstruction
                deadline = time.monotonic() + 55
                while time.monotonic() < deadline:
                    raw = observed_events.stream.getvalue() + worker_log.read_text(
                        encoding="utf-8"
                    )
                    captured, coverage = read_events(raw.splitlines())
                    related = reconstruct(captured, request_id)
                    if (
                        any(row["event"] == "task.failed" for row in related)
                        and Document.objects.get(pk=document_b.pk).chunks.exists()
                    ):
                        break
                    assert worker.poll() is None, (
                        "subprocess worker exited unexpectedly"
                    )
                    time.sleep(0.2)
                else:
                    pytest.fail("X01 terminal chain not observed before test deadline")
            finally:
                stopped.set()
                thread.join(timeout=15)
                worker.terminate()
                worker.wait(timeout=15)
                with app.connection_for_write() as broker_connection:
                    broker_connection.default_channel.queue_delete(queue)
                    broker_connection.default_channel.exchange_delete(queue)
                app.close()
        assert not thread.is_alive() and not b_errors
        assert b_statuses and all(status in {200, 201} for status in b_statuses)
        # These are the raw formatted lines written during real component execution.
        raw = observed_events.stream.getvalue() + worker_log.read_text(encoding="utf-8")
        captured, coverage = read_events(raw.splitlines())
        assert coverage["invalid_lines"] == 0
        related = reconstruct(captured, request_id)
        assert all(
            row.get("institution_id", a.institution.pk) == a.institution.pk
            for row in related
        )
        assert any(row.get("institution_id") == a.institution.pk for row in related)
        assert not {row.get("request_id") for row in related} & set(b_request_ids)
        assert any(row.get("institution_id") == b.institution.pk for row in captured)
        index_events = [
            row for row in related if row.get("task_name") == tasks.index_document.name
        ]
        starts = [row for row in index_events if row["event"] == "task.started"]
        assert [row["attempt"] for row in starts] == [1, 2, 3, 4]
        assert len({row["task_id"] for row in starts}) == 1
        assert sum(row["event"] == "task.retry" for row in index_events) == 3
        assert sum(row["event"] == "task.failed" for row in index_events) == 1
        processing = [row for row in related if row["event"] == "document.processing"]
        assert len(processing) == 1 and processing[0]["outcome"] == "success"
        indexing = [row for row in related if row["event"] == "document.indexing"]
        assert len(indexing) == 4 and all(
            row["failed_stage"] == "embed" for row in indexing
        )
        assert (
            indexing[-1]["outcome"] == "failure"
            and indexing[-1]["recovery"] == "reindex"
        )
        calls = [row for row in related if row["event"] == "provider.call"]
        assert len(calls) == len({row["call_id"] for row in calls}) == 8
        known = [row for row in calls if row["usage_status"] == "reported"]
        unknown = [row for row in calls if row["usage_status"] == "unknown"]
        assert len(known) == len(unknown) == 4
        assert sum(row["total_tokens"] for row in known) == 68
        assert all(row["error_category"] == "rate_limited" for row in unknown)
        assert all("total_tokens" not in row for row in unknown)
        document_a.refresh_from_db()
        assert document_a.status == "ready" and not document_a.chunks.exists()
        assert all(row.get("correlation_id") == request_id for row in related)
        assert MARKER not in raw
        for client in (a.api, b.api):
            token = client._credentials["HTTP_AUTHORIZATION"].split()[1]
            assert token not in raw
        assert events.context() == {}
        metrics = aggregate(raw.splitlines(), request_id=request_id)
        assert metrics["coverage"]["usage"]["by_status"]["reported"] == 4
        assert metrics["coverage"]["usage"]["by_status"]["unknown"] == 4
        evidence = os.environ.get("CLARUS_BK022_EVIDENCE_DIR")
        if evidence:
            destination = Path(evidence)
            destination.mkdir(parents=True, exist_ok=True)
            (destination / "x01.jsonl").write_text(raw, encoding="utf-8")
            (destination / ("x01-" + request_id + ".jsonl")).write_text(
                raw, encoding="utf-8"
            )
            summary = {
                "status": "passed",
                "request_id": request_id,
                "source": "actual HTTP + Redis + subprocess Celery + real domain tasks + fake provider",
                "index_attempts": [row["attempt"] for row in starts],
                "provider_calls": len(calls),
                "reported_calls": len(known),
                "unknown_calls": len(unknown),
                "known_total_tokens": 68,
                "failed_stage": "embed",
                "recovery": "reindex",
                "document_status": document_a.status,
                "chunks": document_a.chunks.count(),
                "institution_b_http_operations": len(b_statuses),
                "sensitive_marker_found": False,
                "metrics": metrics,
            }
            (destination / "x01-result.json").write_text(
                json.dumps(summary, indent=2) + "\n", encoding="utf-8"
            )
