"""Phase C stage attribution and separation of task success from domain state."""

import json
from unittest.mock import Mock

import pytest
from apps.documents import indexing, processing, tasks
from apps.documents.embeddings import TransientEmbeddingError
from apps.documents.limits import DocumentProcessingError
from apps.documents.models import Chunk, Document
from config.observability import events
from django.db import IntegrityError

from .test_document_processing import attach
from .test_documents_api import tenants as tenant_fixture
from .test_indexing import ready

tenants = tenant_fixture
pytestmark = pytest.mark.django_db
MARKER = "PRIVATE_DOC_MARKER_BK022"


@pytest.mark.parametrize("stage", ["extract", "normalize", "chunk_check", "finalize"])
def test_E02_E03_stage_and_privacy(tenants, monkeypatch, observed_events, stage):
    document = tenants[0].documents[0]
    attached = attach(document, MARKER.encode(), "application/pdf")
    monkeypatch.setattr(processing, "_extract", Mock(return_value=MARKER))
    target = {
        "extract": "_extract",
        "normalize": "normalize_text",
        "chunk_check": "check_chunks",
        "finalize": "_finalize",
    }[stage]
    monkeypatch.setattr(
        processing,
        target,
        Mock(side_effect=DocumentProcessingError("content_too_large")),
    )
    processing.process_document(document.pk, attached.pk, 0)
    row = [row for row in observed_events() if row["event"] == "document.processing"][
        -1
    ]
    assert row["failed_stage"] == stage
    assert row["institution_id"] == document.institution_id
    assert row["processing_attempt"] == 1
    assert row["processing_generation"] == 0
    assert row["outcome"] == "failure"
    assert stage in row["stage_durations_ms"]
    assert MARKER not in json.dumps(observed_events())
    document.refresh_from_db()
    assert document.status == "failed"
    assert events.context() == {}


def test_E08_task_success_document_failed(tenants, settings, observed_events):
    settings.CELERY_TASK_EAGER_PROPAGATES = False
    document = tenants[0].documents[0]
    attached = attach(document, b"invalid synthetic PDF", "application/pdf")
    result = tasks.process_document.apply(args=[document.pk, attached.pk, 0])
    document.refresh_from_db()
    assert result.successful() and document.status == "failed"
    rows = observed_events()
    assert any(
        row["event"] == "document.processing" and row["outcome"] == "failure"
        for row in rows
    )
    assert any(row["event"] == "task.succeeded" for row in rows)
    assert not any(row["event"] == "task.failed" for row in rows)


@pytest.mark.parametrize("stage", ["embed", "index_write"])
def test_E04_E05_index_failure_keeps_ready(
    tenants, monkeypatch, observed_events, stage
):
    document = ready(tenants[0].documents[0], text=MARKER)
    monkeypatch.setattr(indexing, "embed_texts", Mock(return_value=[[1.0] * 1536]))
    if stage == "embed":
        monkeypatch.setattr(
            indexing,
            "embed_texts",
            Mock(side_effect=TransientEmbeddingError("embedding_provider_unavailable")),
        )
    else:
        monkeypatch.setattr(
            Chunk.objects, "bulk_create", Mock(side_effect=IntegrityError(MARKER))
        )
    with events.scoped_context(attempt=4):
        with pytest.raises((TransientEmbeddingError, IntegrityError)):
            indexing.index_document(document.pk, document.processing_attempt)
    document.refresh_from_db()
    assert document.status == "ready" and not document.chunks.exists()
    row = [row for row in observed_events() if row["event"] == "document.indexing"][-1]
    assert row["failed_stage"] == stage and row["outcome"] == "failure"
    assert row["recovery"] == "reindex"
    assert row["institution_id"] == document.institution_id
    assert MARKER not in json.dumps(observed_events())


def test_E07_obsolete_not_incident(tenants, observed_events):
    document = tenants[0].documents[0]
    attached = attach(document)
    processing.process_document(document.pk, attached.pk, 99)
    indexing.index_document(document.pk, 99)
    rows = [row for row in observed_events() if row["event"].startswith("document.")]
    assert [row["outcome"] for row in rows] == ["obsolete", "obsolete"]
    assert all(row["level"] == "INFO" for row in rows)


def test_B12_command_own_correlation(tenants, monkeypatch, observed_events):
    from django.core.management import call_command

    ready(tenants[0].documents[0])
    monkeypatch.setattr(indexing, "embed_texts", Mock(return_value=[[1.0] * 1536]))
    call_command("index_documents", document_id=tenants[0].documents[0].pk)
    row = [row for row in observed_events() if row["event"] == "document.indexing"][-1]
    assert row["service"] == "command"
    assert row["correlation_origin"] == "command"
    assert events.valid_id(row["correlation_id"])
    assert "request_id" not in row
    assert events.context() == {}


def test_H01_admin_backend_institution(tenants, observed_events):
    a, b = tenants
    response = a.api.get("/api/documents/", HTTP_X_INSTITUTION_ID=str(b.institution.pk))
    assert response.status_code == 200
    row = [
        row
        for row in observed_events()
        if row.get("request_id") == response["X-Request-ID"]
        and row["event"] == "http.request"
    ][-1]
    assert row["institution_id"] == a.institution.pk, "untrusted institution source"


def test_E07_permanent_error_after_superseded_claim(
    tenants, monkeypatch, observed_events
):
    document = tenants[0].documents[0]
    attached = attach(document)

    def obsolete_read(file):
        Document.objects.filter(pk=document.pk).update(
            processing_generation=1, status="pending"
        )
        raise DocumentProcessingError("corrupted_file")

    monkeypatch.setattr(processing, "_read_file", obsolete_read)
    processing.process_document(document.pk, attached.pk, 0)
    row = [row for row in observed_events() if row["event"] == "document.processing"][
        -1
    ]
    assert row["outcome"] == "obsolete" and row["level"] == "INFO"
    document.refresh_from_db()
    assert document.status == "pending" and document.processing_generation == 1


def test_H01_resolver_pattern_kept_without_private_path(tenants, observed_events):
    a = tenants[0]
    response = a.api.get(f"/api/documents/{a.documents[0].pk}/")
    row = [
        row
        for row in observed_events()
        if row.get("request_id") == response["X-Request-ID"]
        and row["event"] == "http.request"
    ][-1]
    assert "route" in row and "pk" in row["route"]
    assert row["route"] != f"/api/documents/{a.documents[0].pk}/"


def test_transient_command_is_failure_with_reindex_not_scheduled_retry(
    tenants, monkeypatch, observed_events
):
    document = ready(tenants[0].documents[0])
    monkeypatch.setattr(
        indexing,
        "embed_texts",
        Mock(side_effect=TransientEmbeddingError("embedding_provider_unavailable")),
    )
    with pytest.raises(TransientEmbeddingError):
        indexing.index_document(document.pk, document.processing_attempt)
    row = [row for row in observed_events() if row["event"] == "document.indexing"][-1]
    assert row["outcome"] == "failure" and row["recovery"] == "reindex"
