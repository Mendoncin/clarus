from unittest.mock import patch
from urllib.parse import quote

import pytest
from apps.accounts.models import User
from apps.documents.models import Document, DocumentFile
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import InMemoryUploadedFile, SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.urls import reverse
from rest_framework.test import APIClient

from .test_documents_api import authenticated_client
from .test_documents_api import tenants as tenant_fixture

tenants = tenant_fixture

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("mock_index_publication")]
PDF = b"%PDF-1.7\nexample"
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def url(document):
    return f"/api/documents/{document.pk}/file/"


def upload(api, document, name="original.PDF", data=PDF, mime="application/pdf"):
    return api.post(
        url(document),
        {"file": SimpleUploadedFile(name, data, mime)},
        format="multipart",
    )


def attach(tenant):
    document = tenant.documents[0]
    assert upload(tenant.api, document).status_code == 201
    return DocumentFile.objects.get(document=document)


def assert_empty(tmp_path):
    assert not DocumentFile.objects.exists()
    assert not [path for path in tmp_path.rglob("*") if path.is_file()]


@pytest.mark.parametrize(
    "name,data,mime,extension",
    [
        ("original.PDF", PDF, "application/pdf", ".pdf"),
        ("original.docx", b"PK\x03\x04shallow", DOCX_MIME, ".docx"),
        ("original.txt", "Olá\n".encode(), "text/plain", ".txt"),
    ],
)
def test_valid_upload(tenants, name, data, mime, extension):
    a, _ = tenants
    document = a.documents[0]
    before = Document.objects.values().get(pk=document.pk)
    response = upload(a.api, document, name, data, mime)
    assert response.status_code == 201
    attached = DocumentFile.objects.get(document=document)
    assert attached.file.storage.exists(attached.file.name)
    with attached.file.open("rb") as stream:
        assert stream.read() == data
    assert "original" not in attached.file.name
    assert attached.file.name.endswith(extension)
    assert response.json() == {
        "original_name": name,
        "content_type": mime,
        "size": len(data),
        "created_at": attached.created_at.isoformat().replace("+00:00", "Z"),
    }
    assert attached.content_type == mime
    assert Document.objects.values().get(pk=document.pk) == before
    metadata = a.api.get(f"/api/documents/{document.pk}/").json()["file"]
    assert metadata == response.json()
    assert attached.file.name not in str(metadata)


@pytest.mark.parametrize(
    "name,data,mime",
    [
        ("empty.pdf", b"", "application/pdf"),
        ("bad.exe", PDF, "application/pdf"),
        ("bad.html", b"<html>", "text/html"),
        ("bad.pdf.exe", PDF, "application/pdf"),
        ("bad.csv", b"a,b", "text/csv"),
        ("bad.pdf", PDF, "text/plain"),
        ("bad.pdf", b"not PDF", "application/pdf"),
        ("bad.docx", b"not ZIP", DOCX_MIME),
        ("bad.txt", b"text\x00", "text/plain"),
        ("bad.txt", b"\xff", "text/plain"),
        ("bad.txt", b"truncated\xc3", "text/plain"),
    ],
)
def test_invalid_upload(tenants, tmp_path, name, data, mime):
    a, _ = tenants
    response = upload(a.api, a.documents[0], name, data, mime)
    assert response.status_code == 400
    assert set(response.json()) == {"file"}
    assert_empty(tmp_path)


def test_missing_and_long_filename(tenants, tmp_path):
    a, _ = tenants
    target = url(a.documents[0])
    assert a.api.post(target, {}, format="multipart").status_code == 400
    # A raw multipart body bypasses the test UploadedFile's own name truncation.
    body = (
        '--boundary\r\nContent-Disposition: form-data; name="file"; filename="'
        + "a" * 256
        + '.pdf"\r\nContent-Type: application/pdf\r\n\r\n%PDF-1.7\r\n--boundary--\r\n'
    ).encode()
    response = a.api.post(
        target, body, content_type="multipart/form-data; boundary=boundary"
    )
    assert response.status_code == 400
    assert set(response.json()) == {"file"}
    assert_empty(tmp_path)


@pytest.mark.parametrize(
    "content_type",
    ["application/json", "text/plain", "application/x-www-form-urlencoded"],
)
def test_unsupported_media(tenants, tmp_path, content_type):
    a, _ = tenants
    assert (
        a.api.post(url(a.documents[0]), b"{}", content_type=content_type).status_code
        == 415
    )
    assert_empty(tmp_path)


@pytest.mark.parametrize("extra", [0, 1])
def test_size_boundary(tenants, settings, tmp_path, extra):
    settings.CLARUS_DOCUMENT_FILE_MAX_SIZE = len(PDF)
    a, _ = tenants
    response = upload(a.api, a.documents[0], data=PDF + b"x" * extra)
    assert response.status_code == (400 if extra else 201)
    if extra:
        assert_empty(tmp_path)


def test_duplicate_preserves_original(tenants, tmp_path):
    a, _ = tenants
    attached = attach(a)
    assert upload(a.api, a.documents[0]).status_code == 409
    assert DocumentFile.objects.get(document=a.documents[0]).pk == attached.pk
    assert len([path for path in tmp_path.rglob("*") if path.is_file()]) == 1


@pytest.mark.parametrize("method", ["get", "post", "delete", "head"])
def test_foreign_admin_access(tenants, method):
    a, b = tenants
    attached = attach(b)
    before = list(DocumentFile.objects.values())
    assert getattr(a.api, method)(url(b.documents[0])).status_code == 404
    assert list(DocumentFile.objects.values()) == before
    with attached.file.open("rb") as stream:
        assert stream.read() == PDF


@pytest.mark.parametrize("method", ["post", "delete"])
@pytest.mark.parametrize("target", ["own", "foreign", "missing"])
def test_member_writes_uniformly_denied(tenants, method, target):
    a, b = tenants
    attached = attach(a)
    target_url = {
        "own": url(a.documents[0]),
        "foreign": url(b.documents[0]),
        "missing": "/api/documents/999999/file/",
    }[target]
    assert getattr(a.member_api, method)(target_url).status_code == 403
    assert DocumentFile.objects.filter(pk=attached.pk).exists()
    assert attached.file.storage.exists(attached.file.name)


@pytest.mark.parametrize("method", ["get", "post", "delete", "head", "options"])
@pytest.mark.parametrize("token", [None, "invalid"])
def test_auth_required(method, token):
    api = APIClient()
    if token:
        api.credentials(HTTP_AUTHORIZATION=f"Token {token}")
    assert getattr(api, method)("/api/documents/999999/file/").status_code == 401


@pytest.mark.parametrize("superuser", [False, True])
def test_internal_user_denied(superuser):
    user = User.objects.create_user(
        "internal@example.com", is_staff=True, is_superuser=superuser
    )
    api = authenticated_client(user)
    for method in ("get", "post", "delete", "head", "options"):
        assert getattr(api, method)("/api/documents/999999/file/").status_code == 403


def test_inactive_institution(tenants):
    a, _ = tenants
    attached = attach(a)
    a.institution.is_active = False
    a.institution.save()
    for method in ("get", "post", "delete", "head", "options"):
        assert getattr(a.api, method)(url(a.documents[0])).status_code == 403
    assert attached.file.storage.exists(attached.file.name)


@pytest.mark.parametrize("name", ["original.pdf", "relatório.pdf"])
@pytest.mark.parametrize("role", ["admin", "member"])
def test_download(tenants, name, role):
    a, b = tenants
    assert upload(a.api, a.documents[0], name=name).status_code == 201
    api = a.api if role == "admin" else a.member_api
    response = api.get(url(a.documents[0]), HTTP_ACCEPT="application/pdf")
    assert response.status_code == 200
    assert b"".join(response.streaming_content) == PDF
    assert response["Content-Type"] == "application/pdf"
    assert response["Content-Length"] == str(len(PDF))
    assert response["Cache-Control"] == "private, no-store"
    assert response["Content-Disposition"].startswith("attachment;")
    assert quote(name) in response["Content-Disposition"]
    assert a.member_api.get(url(b.documents[0])).status_code == 404


def test_missing_file_and_missing_blob(tenants, caplog):
    a, _ = tenants
    target = url(a.documents[0])
    assert a.api.get(target).json()["code"] == "file_not_found"
    assert a.api.delete(target).status_code == 404
    attached = attach(a)
    attached.file.storage.delete(attached.file.name)
    response = a.api.get(target)
    assert response.status_code == 404
    assert response.json()["code"] == "file_blob_missing"
    assert "blob missing" in caplog.text
    assert attached.file.name not in str(response.json())
    assert a.api.delete(target).status_code == 204
    assert not DocumentFile.objects.exists()


def test_no_public_media_or_replacement_methods(tenants):
    a, _ = tenants
    attached = attach(a)
    assert APIClient().get(f"/media/{attached.file.name}").status_code == 404
    for method in ("put", "patch"):
        assert getattr(a.api, method)(url(a.documents[0])).status_code == 405


def test_remove_and_reupload(tenants, django_capture_on_commit_callbacks):
    a, _ = tenants
    document = a.documents[0]
    attached = attach(a)
    before = Document.objects.values().get(pk=document.pk)
    with django_capture_on_commit_callbacks(execute=True):
        assert a.api.delete(url(document)).status_code == 204
        assert not DocumentFile.objects.exists()
        assert attached.file.storage.exists(attached.file.name)
    assert not attached.file.storage.exists(attached.file.name)
    assert Document.objects.values().get(pk=document.pk) == before
    assert a.api.delete(url(document)).status_code == 404
    assert upload(a.api, document).status_code == 201
    assert DocumentFile.objects.get(document=document).file.name != attached.file.name


@pytest.mark.parametrize("status", ["processing", "ready", "failed"])
def test_lifecycle_conflict(tenants, status, django_capture_on_commit_callbacks):
    a, _ = tenants
    attached = attach(a)
    Document.objects.filter(pk=a.documents[0].pk).update(
        status=status, processed_text="Valid content" if status == "ready" else ""
    )
    before = Document.objects.values().get(pk=a.documents[0].pk)
    assert a.api.delete(url(a.documents[0])).status_code == 409
    assert upload(a.api, a.documents[0]).status_code == 409
    assert DocumentFile.objects.filter(pk=attached.pk).exists()
    assert attached.file.storage.exists(attached.file.name)
    Document.objects.filter(pk=a.documents[1].pk).update(
        status=status, processed_text="Valid content" if status == "ready" else ""
    )
    assert upload(a.api, a.documents[1]).status_code == 409
    assert Document.objects.values().get(pk=a.documents[0].pk) == before
    with django_capture_on_commit_callbacks(execute=True):
        assert a.api.delete(f"/api/documents/{a.documents[0].pk}/").status_code == 204
        assert not Document.objects.filter(pk=a.documents[0].pk).exists()
        assert not DocumentFile.objects.filter(pk=attached.pk).exists()
        assert attached.file.storage.exists(attached.file.name)
    assert not attached.file.storage.exists(attached.file.name)


@pytest.mark.parametrize("path", ["api", "orm", "queryset", "admin"])
def test_parent_cascade(
    tenants, path, admin_client, django_capture_on_commit_callbacks
):
    a, _ = tenants
    attached = attach(a)
    document = a.documents[0]
    with django_capture_on_commit_callbacks(execute=True):
        if path == "api":
            assert a.api.delete(f"/api/documents/{document.pk}/").status_code == 204
        elif path == "orm":
            document.delete()
        elif path == "queryset":
            Document.objects.filter(pk=document.pk).delete()
        else:
            response = admin_client.post(
                reverse("admin:documents_document_delete", args=[document.pk]),
                {"post": "yes"},
            )
            assert response.status_code == 302
        assert not DocumentFile.objects.filter(pk=attached.pk).exists()
        assert attached.file.storage.exists(attached.file.name)
    assert not attached.file.storage.exists(attached.file.name)


def test_delete_rollback_keeps_blob_and_metadata(
    tenants, django_capture_on_commit_callbacks
):
    a, _ = tenants
    attached = attach(a)
    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        with pytest.raises(RuntimeError), transaction.atomic():
            DocumentFile.objects.filter(pk=attached.pk).delete()
            raise RuntimeError("rollback")
    assert callbacks == []
    assert DocumentFile.objects.filter(pk=attached.pk).exists()
    assert attached.file.storage.exists(attached.file.name)


def test_storage_write_failure(tenants, tmp_path):
    a, _ = tenants
    storage = DocumentFile._meta.get_field("file").storage
    with patch.object(storage, "save", side_effect=OSError("private backend details")):
        response = upload(a.api, a.documents[0])
    assert response.status_code == 503
    assert response.json()["code"] == "storage_unavailable"
    assert "private backend" not in str(response.json())
    assert_empty(tmp_path)


def test_database_failure_after_save(tenants, tmp_path):
    a, b = tenants
    existing = attach(b)
    storage = existing.file.storage

    def fail_insert(instance, *args, **kwargs):
        assert storage.exists(instance.file.name)
        raise IntegrityError("concurrent constraint failure")

    with patch.object(DocumentFile, "save", fail_insert):
        assert upload(a.api, a.documents[0]).status_code == 409
    assert list(DocumentFile.objects.values_list("pk", flat=True)) == [existing.pk]
    assert storage.exists(existing.file.name)
    assert len([path for path in tmp_path.rglob("*") if path.is_file()]) == 1


def test_post_commit_delete_failure(
    tenants, caplog, django_capture_on_commit_callbacks
):
    a, _ = tenants
    attached = attach(a)
    with patch.object(attached.file.storage, "delete", side_effect=OSError("failure")):
        with django_capture_on_commit_callbacks(execute=True):
            assert a.api.delete(url(a.documents[0])).status_code == 204
    assert not DocumentFile.objects.exists()
    record = next(
        record for record in caplog.records if record.name == "apps.documents.signals"
    )
    assert record.levelname == "ERROR"
    assert record.document_id == a.documents[0].pk
    assert record.document_file_id == attached.pk
    assert record.storage_key == attached.file.name
    assert record.exc_info[0] is OSError
    assert str(record.exc_info[1]) == "failure"
    assert record.exc_info[2] is not None
    assert attached.file.storage.exists(attached.file.name)


@pytest.mark.parametrize("cleanup_fails", [False, True])
def test_partial_storage_write_cleanup(tenants, caplog, cleanup_fails):
    a, _ = tenants
    document = a.documents[0]
    before = Document.objects.values().get(pk=document.pk)
    storage = DocumentFile._meta.get_field("file").storage
    unrelated_name = storage.save("documents/unrelated.pdf", ContentFile(PDF))

    def failing_chunks(self, chunk_size=None):
        yield PDF[:5]
        raise OSError("simulated partial write failure")

    real_delete = storage.delete

    def cleanup(name):
        # The real FileSystemStorage.save has left an actual partial blob.
        assert name != unrelated_name
        with storage.open(name, "rb") as stream:
            assert stream.read() == PDF[:5]
        if cleanup_fails:
            raise OSError("simulated cleanup failure")
        real_delete(name)

    with (
        patch.object(InMemoryUploadedFile, "chunks", failing_chunks),
        patch.object(storage, "delete", side_effect=cleanup) as delete,
    ):
        response = upload(a.api, document)

    assert response.status_code == 503
    assert response.json() == {
        "detail": "File storage is unavailable.",
        "code": "storage_unavailable",
    }
    assert not DocumentFile.objects.exists()
    assert Document.objects.values().get(pk=document.pk) == before
    delete.assert_called_once()
    attempted_name = delete.call_args.args[0]
    assert storage.exists(attempted_name) is cleanup_fails
    with storage.open(unrelated_name, "rb") as stream:
        assert stream.read() == PDF
    records = [
        record for record in caplog.records if record.name.startswith("apps.documents.")
    ]
    assert len(records) == (2 if cleanup_fails else 1)
    assert records[0].name == "apps.documents.views"
    assert str(records[0].exc_info[1]) == "simulated partial write failure"
    for record in records:
        assert record.levelname == "ERROR"
        assert record.document_id == document.pk
        assert record.storage_key == attempted_name
        assert record.exc_info[0] is OSError
        assert record.exc_info[2] is not None
    if cleanup_fails:
        assert records[1].name == "apps.documents.signals"
        assert str(records[1].exc_info[1]) == "simulated cleanup failure"


@pytest.mark.parametrize(
    "fields", [{"original_name": ""}, {"size": 0}, {"size": -1}, {"document": None}]
)
def test_model_constraints(tenants, fields):
    a, _ = tenants
    values = {
        "document": a.documents[0],
        "file": "documents/test.pdf",
        "original_name": "test.pdf",
        "content_type": "application/pdf",
        "size": 10,
    }
    values.update(fields)
    with pytest.raises(IntegrityError), transaction.atomic():
        DocumentFile.objects.create(**values)


def test_model_valid_and_unique(tenants):
    a, _ = tenants
    attached = attach(a)
    attached.full_clean()
    with pytest.raises(IntegrityError), transaction.atomic():
        DocumentFile.objects.create(
            document=a.documents[0],
            file="documents/other.pdf",
            original_name="other.pdf",
            content_type="application/pdf",
            size=10,
        )
    assert DocumentFile.objects.count() == 1


def test_admin_metadata_only(tenants, admin_client):
    a, _ = tenants
    attached = attach(a)
    response = admin_client.get(
        reverse("admin:documents_document_change", args=[a.documents[0].pk])
    )
    assert response.status_code == 200
    html = response.content.decode()
    assert attached.original_name in html
    assert attached.file.name not in html
    assert 'type="file"' not in html


def test_file_options_does_not_disclose_objects(tenants):
    a, b = tenants
    attach(a)
    for api in (a.api, a.member_api):
        responses = [
            api.options(target).json()
            for target in (
                url(a.documents[0]),
                url(b.documents[0]),
                "/api/documents/999999/file/",
            )
        ]
        assert responses[0] == responses[1] == responses[2]


def test_concurrent_one_to_one_conflict_preserves_winner(tenants, tmp_path):
    a, _ = tenants
    # Reproduce the race: the losing request observed no file before the winner
    # inserted its row. Exercise the real unique constraint on the losing INSERT.
    stale_document = Document.objects.select_related("file").get(pk=a.documents[0].pk)
    winner = attach(a)
    with patch(
        "apps.documents.views.DocumentViewSet.get_object", return_value=stale_document
    ):
        assert upload(a.api, a.documents[0]).status_code == 409
    assert DocumentFile.objects.get(document=a.documents[0]).pk == winner.pk
    with winner.file.open("rb") as stream:
        assert stream.read() == PDF
    assert len([path for path in tmp_path.rglob("*") if path.is_file()]) == 1


def test_canonical_mime_is_not_client_declaration(tenants, settings):
    settings.CLARUS_DOCUMENT_FILE_FORMATS = {
        ".pdf": ("application/pdf", "application/x-pdf")
    }
    a, _ = tenants
    response = upload(a.api, a.documents[0], mime="application/x-pdf")
    assert response.status_code == 201
    assert response.json()["content_type"] == "application/pdf"
    assert (
        DocumentFile.objects.get(document=a.documents[0]).content_type
        == "application/pdf"
    )


def test_utf8_across_chunk_boundary(tenants):
    a, _ = tenants
    data = b"a" * (64 * 1024 - 1) + "é".encode()
    assert (
        upload(a.api, a.documents[0], "text.txt", data, "text/plain").status_code == 201
    )
    with DocumentFile.objects.get(document=a.documents[0]).file.open("rb") as stream:
        assert stream.read() == data


def test_filename_sanitized_and_storage_identity_random(tenants):
    a, _ = tenants
    response = upload(a.api, a.documents[0], name="C:\\private\\report.pdf")
    assert response.status_code == 201
    assert response.json()["original_name"] == "report.pdf"
    attached = DocumentFile.objects.get(document=a.documents[0])
    from uuid import UUID

    assert (
        UUID(attached.file.name.removeprefix("documents/").removesuffix(".pdf")).version
        == 4
    )


def test_unrelated_save_error_is_not_storage_failure(tenants, tmp_path):
    a, _ = tenants
    with patch.object(
        DocumentFile, "save", side_effect=ValueError("programming error")
    ):
        with pytest.raises(ValueError, match="programming error"):
            upload(a.api, a.documents[0])
    assert_empty(tmp_path)
