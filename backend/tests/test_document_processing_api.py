from unittest.mock import patch

import pytest
from apps.documents import processing, tasks
from apps.documents.models import Document, DocumentFile
from apps.documents.serializers import DocumentSerializer
from django.db import IntegrityError, connection, transaction
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from .test_document_files import upload
from .test_document_files import url as file_url
from .test_document_processing import attach
from .test_documents_api import tenants as tenant_fixture

tenants = tenant_fixture
pytestmark = pytest.mark.django_db


def url(document):
    return f"/api/documents/{document.pk}/process/"


@pytest.mark.parametrize("status", ["pending", "processing", "ready", "failed"])
def test_reprocess_resets_and_dispatches(
    tenants, status, django_capture_on_commit_callbacks
):
    a, _ = tenants
    document = a.documents[0]
    attached = attach(document)
    Document.objects.filter(pk=document.pk).update(
        status=status,
        processed_text="old content" if status == "ready" else "",
        processing_error="corrupted_file" if status == "failed" else "",
        processed_at=timezone.now() if status == "ready" else None,
    )
    with patch.object(tasks.process_document, "delay") as delay:
        with django_capture_on_commit_callbacks(execute=True) as callbacks:
            response = a.api.post(url(document))
            assert response.status_code == 202
            assert response.json()["status"] == "pending"
            assert response.json()["processing_error"] == ""
            assert response.json()["processed_at"] is None
            assert "processed_text" not in response.json()
            delay.assert_not_called()
            document.refresh_from_db()
            assert document.processed_text == ""
            assert document.updated_at > document.created_at
        assert len(callbacks) == 1
        delay.assert_called_once_with(document.pk, attached.pk)


@pytest.mark.parametrize("target", ["own", "foreign", "missing"])
def test_member_non_enumeration(tenants, target):
    a, b = tenants
    endpoint = {
        "own": url(a.documents[0]),
        "foreign": url(b.documents[0]),
        "missing": "/api/documents/999999/process/",
    }[target]
    before = list(Document.objects.values())
    assert a.member_api.post(endpoint).status_code == 403
    assert list(Document.objects.values()) == before


def test_foreign_and_missing_admin(tenants):
    a, b = tenants
    before = list(Document.objects.values())
    assert a.api.post(url(b.documents[0])).status_code == 404
    assert a.api.post("/api/documents/999999/process/").status_code == 404
    assert list(Document.objects.values()) == before


def test_auth_and_active_institution(tenants):
    a, _ = tenants
    assert APIClient().post(url(a.documents[0])).status_code == 401
    a.institution.is_active = False
    a.institution.save()
    assert a.api.post(url(a.documents[0])).status_code == 403


def test_missing_file_is_404_without_mutation(
    tenants, django_capture_on_commit_callbacks
):
    a, _ = tenants
    document = a.documents[0]
    before = list(Document.objects.values())
    with django_capture_on_commit_callbacks() as callbacks:
        response = a.api.post(url(document))
    assert response.status_code == 404 and response.json()["code"] == "file_not_found"
    assert not callbacks and list(Document.objects.values()) == before


def test_missing_blob_reset_does_not_read_storage(tenants):
    a, _ = tenants
    document = a.documents[0]
    attached = attach(document)
    attached.file.storage.delete(attached.file.name)
    with patch.object(
        attached.file.storage, "open", side_effect=AssertionError("no sync IO")
    ):
        assert a.api.post(url(document)).status_code == 202
    processing.process_document(document.pk, attached.pk)
    document.refresh_from_db()
    assert document.processing_error == "file_missing"


def test_upload_dispatch_after_commit_and_eager_processing(
    tenants, django_capture_on_commit_callbacks
):
    a, _ = tenants
    document = a.documents[0]
    with patch.object(
        tasks.process_document, "delay", wraps=tasks.process_document.delay
    ) as delay:
        with django_capture_on_commit_callbacks(execute=True) as callbacks:
            response = upload(
                a.api, document, "hello.txt", b"Hello world", "text/plain"
            )
            assert response.status_code == 201
            attached = DocumentFile.objects.get(document=document)
            document.refresh_from_db()
            assert document.status == "pending"
            delay.assert_not_called()
        assert len(callbacks) == 1
        delay.assert_called_once_with(document.pk, attached.pk)
    document.refresh_from_db()
    assert document.status == "ready" and document.processed_text == "Hello world"


def test_upload_insert_rollback_never_publishes(
    tenants, django_capture_on_commit_callbacks
):
    a, _ = tenants
    with patch.object(tasks.process_document, "delay") as delay:
        with django_capture_on_commit_callbacks(execute=True) as callbacks:
            with patch.object(
                DocumentFile, "save", side_effect=IntegrityError("insert fails")
            ):
                assert upload(a.api, a.documents[0]).status_code == 409
        assert not callbacks
        delay.assert_not_called()
    assert not DocumentFile.objects.exists()


def test_dispatch_registration_rolled_back(tenants, django_capture_on_commit_callbacks):
    a, _ = tenants
    attached = attach(a.documents[0])
    with patch.object(tasks.process_document, "delay") as delay:
        with django_capture_on_commit_callbacks(execute=True) as callbacks:
            with transaction.atomic():
                processing.dispatch_after_commit(a.documents[0].pk, attached.pk)
                transaction.set_rollback(True)
        assert not callbacks
        delay.assert_not_called()


@pytest.mark.django_db(transaction=True)
def test_broker_failure_preserves_upload(tenants, caplog):
    a, _ = tenants
    document = a.documents[0]

    def publication(document_id, file_id):
        assert not connection.in_atomic_block
        assert DocumentFile.objects.filter(pk=file_id, document_id=document_id).exists()
        raise RuntimeError("broker unavailable")

    with patch.object(
        tasks.process_document, "delay", side_effect=publication
    ) as delay:
        response = upload(a.api, document, "hello.txt", b"Hello", "text/plain")
    delay.assert_called_once()
    assert response.status_code == 201
    attached = DocumentFile.objects.get(document=document)
    document.refresh_from_db()
    assert document.status == "pending" and attached.file.storage.exists(
        attached.file.name
    )
    record = next(
        record for record in caplog.records if record.name == processing.__name__
    )
    assert record.document_id == document.pk and record.document_file_id == attached.pk
    assert "broker unavailable" not in str(response.json())


def test_insert_rollback_after_dispatch_registration(
    tenants, tmp_path, django_capture_on_commit_callbacks
):
    a, _ = tenants

    def register_then_fail(document_id, file_id):
        processing.dispatch_after_commit(document_id, file_id)
        raise IntegrityError("transaction rolled back")

    with patch.object(tasks.process_document, "delay") as delay:
        with django_capture_on_commit_callbacks(execute=True) as callbacks:
            with patch(
                "apps.documents.views.dispatch_after_commit",
                side_effect=register_then_fail,
            ):
                assert upload(a.api, a.documents[0]).status_code == 409
        assert not callbacks
        delay.assert_not_called()
    assert not DocumentFile.objects.exists()
    assert not [path for path in tmp_path.rglob("*") if path.is_file()]


def test_api_queries_defer_processed_text(tenants):
    a, _ = tenants
    document = a.documents[0]
    attached = attach(document)
    processing.process_document(document.pk, attached.pk)
    with CaptureQueriesContext(connection) as queries:
        listing = a.api.get("/api/documents/")
        detail = a.api.get(f"/api/documents/{document.pk}/")
    assert listing.status_code == detail.status_code == 200
    assert "processed_text" not in detail.json()
    assert not any('"processed_text"' in query["sql"] for query in queries)


def test_worker_wins_delete_locked_recheck(tenants):
    a, _ = tenants
    document = a.documents[0]
    attached = attach(document)
    stale = Document.objects.select_related("file").get(pk=document.pk)
    processing._claim(document.pk, attached.pk)
    with patch("apps.documents.views.DocumentViewSet.get_object", return_value=stale):
        assert a.api.delete(file_url(document)).status_code == 409
    assert DocumentFile.objects.filter(pk=attached.pk).exists()


def test_delete_wins_old_task_noop(tenants):
    a, _ = tenants
    document = a.documents[0]
    attached = attach(document)
    assert a.api.delete(file_url(document)).status_code == 204
    processing.process_document(document.pk, attached.pk)
    document.refresh_from_db()
    assert document.status == "pending" and document.processing_error == ""


def test_upload_locked_recheck_cleans_only_loser(
    tenants, tmp_path, django_capture_on_commit_callbacks
):
    a, _ = tenants
    document = a.documents[0]
    stale = Document.objects.select_related("file").get(pk=document.pk)
    with patch.object(tasks.process_document, "delay") as delay:
        with django_capture_on_commit_callbacks(execute=True):
            assert upload(a.api, document).status_code == 201
            winner = DocumentFile.objects.get(document=document)
            with patch(
                "apps.documents.views.DocumentViewSet.get_object", return_value=stale
            ):
                assert upload(a.api, document).status_code == 409
        delay.assert_called_once_with(document.pk, winner.pk)
    assert len([path for path in tmp_path.rglob("*") if path.is_file()]) == 1
    assert DocumentFile.objects.get(document=document).pk == winner.pk


def test_upload_locked_status_recheck(tenants, tmp_path):
    a, _ = tenants
    document = a.documents[0]
    stale = Document.objects.select_related("file").get(pk=document.pk)
    Document.objects.filter(pk=document.pk).update(status="processing")
    with patch("apps.documents.views.DocumentViewSet.get_object", return_value=stale):
        assert upload(a.api, document).status_code == 409
    assert not DocumentFile.objects.exists()
    assert not [path for path in tmp_path.rglob("*") if path.is_file()]


def test_serializer_cannot_write_processing_fields(tenants):
    a, _ = tenants
    document = a.documents[0]
    response = a.api.patch(
        f"/api/documents/{document.pk}/",
        {
            "status": "ready",
            "processed_text": "injected",
            "processing_error": "injected",
            "processed_at": "2000-01-01T00:00:00Z",
        },
        format="json",
    )
    assert response.status_code == 200
    document.refresh_from_db()
    assert document.status == "pending" and document.processed_text == ""
    assert document.processing_error == "" and document.processed_at is None


def test_metadata_update_cannot_overwrite_worker_result(tenants):
    a, _ = tenants
    document = a.documents[0]
    attached = attach(document)
    serializer = DocumentSerializer(document, data={"name": "Renamed"}, partial=True)
    serializer.is_valid(raise_exception=True)
    processing.process_document(document.pk, attached.pk)
    serializer.save()
    document.refresh_from_db()
    assert document.status == "ready" and document.processed_text == "Hello\nworld"


def test_metadata_edit_during_processing_reschedules(
    tenants, django_capture_on_commit_callbacks
):
    a, _ = tenants
    document = a.documents[0]
    attached = attach(document)
    _, claimed_at = processing._claim(document.pk, attached.pk)
    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        response = a.api.patch(f"/api/documents/{document.pk}/", {"name": "Renamed"})
        assert response.status_code == 200
        assert response.json()["status"] == "processing"
        assert processing._finalize(document.pk, attached.pk, claimed_at, "old") == 0
    assert len(callbacks) == 1
    document.refresh_from_db()
    assert document.name == "Renamed" and document.status == "ready"
    assert document.processed_text == "Hello\nworld"
