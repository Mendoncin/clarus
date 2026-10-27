from io import BytesIO
from unittest.mock import patch
from zipfile import ZipFile

import pytest
from apps.documents import processing, tasks
from apps.documents.models import Document, DocumentFile
from config.jobs import RETRY_POLICY
from django.core.files.base import ContentFile
from django.db import IntegrityError, connection, transaction
from django.utils import timezone
from docx import Document as DocxDocument
from pypdf import PdfWriter
from pypdf.errors import DependencyError
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from .test_documents import assistant as assistant_fixture

assistant = assistant_fixture
pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("mock_index_publication")]
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def pdf_bytes(text="Hello PDF", password=None):
    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=300)
    if text:
        font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
        )
        stream = DecodedStreamObject()
        stream.set_data(f"BT /F1 12 Tf 10 200 Td ({text}) Tj ET".encode())
        page[NameObject("/Contents")] = stream
    if password is not None:
        writer.encrypt(password, algorithm="RC4-128")
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def docx_bytes():
    doc = DocxDocument()
    doc.add_paragraph("Before")
    table = doc.add_table(rows=2, cols=2)
    for cell, text in zip(
        (cell for row in table.rows for cell in row.cells), ["A", "B", "C", "D"]
    ):
        cell.text = text
    doc.add_paragraph("After")
    output = BytesIO()
    doc.save(output)
    return output.getvalue()


@pytest.fixture
def document(assistant):
    return Document.objects.create(
        institution=assistant.institution, assistant=assistant, name="Guide"
    )


def attach(document, data=b"Hello\r\n world", mime="text/plain"):
    attached = DocumentFile(
        document=document,
        original_name="untrusted.pdf",
        content_type=mime,
        size=len(data),
    )
    attached.file.save("untrusted.pdf", ContentFile(data))
    return attached


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("e\u0301", "é"),
        ("e\x00\u0301", "é"),
        ("e\ufeff\u0301", "é"),
        ("1º ² ﬀ", "1º ² ﬀ"),
        (" a\u00a0\u2002b ", "a b"),
        ("a\r\nb\rc", "a\nb\nc"),
        ("a\u2028b\u2029c\vd\fe", "a\nb\nc\nd\ne"),
        ("a\x00\x01b\ufeffc", "abc"),
        (" \ta\t  b\t ", "a b"),
        ("a\n \n\n\n b", "a\n\nb"),
        ("Hello, WORLD!\nwell-being.", "Hello, WORLD!\nwell-being."),
        ("a\u200db", "a\u200db"),
        ("\n\n a\n b\n", "a\nb"),
    ],
)
def test_normalization(raw, expected):
    assert processing.normalize_text(raw) == expected
    assert processing.normalize_text(expected) == expected


@pytest.mark.parametrize(
    "data,mime,expected",
    [
        (b"normal UTF-8", "text/plain", "normal UTF-8"),
        (b"\xef\xbb\xbfHello", "text/plain", "Hello"),
        (pdf_bytes(), "application/pdf", "Hello PDF"),
        (pdf_bytes(password=""), "application/pdf", "Hello PDF"),
        (docx_bytes(), DOCX_MIME, "Before\n\nA\nB\nC\nD\n\nAfter"),
    ],
    ids=["utf8", "bom", "pdf", "empty-password-pdf", "docx"],
)
def test_supported_extraction(document, data, mime, expected):
    attached = attach(document, data, mime)
    processing.process_document(
        document.pk, attached.pk, document.processing_generation
    )
    document.refresh_from_db()
    assert document.status == "ready"
    assert document.processed_text == expected
    assert document.processing_error == ""
    assert document.processed_at is not None


@pytest.mark.parametrize(
    "data,mime,code",
    [
        (b"\xff", "text/plain", "invalid_encoding"),
        (b" \t\r\n", "text/plain", "no_extractable_text"),
        (pdf_bytes(text=""), "application/pdf", "no_extractable_text"),
        (b"%PDF-1.7\ntruncated", "application/pdf", "corrupted_file"),
        (pdf_bytes(password="secret"), "application/pdf", "encrypted_file"),
        (b"PK\x03\x04garbage", DOCX_MIME, "corrupted_file"),
        (b"other", "application/octet-stream", "unsupported_format"),
    ],
    ids=[
        "encoding",
        "blank-txt",
        "blank-pdf",
        "corrupt-pdf",
        "encrypted-pdf",
        "corrupt-docx",
        "unsupported",
    ],
)
def test_permanent_failures(document, data, mime, code, caplog):
    attached = attach(document, data, mime)
    with patch.object(processing, "_read_file", wraps=processing._read_file) as read:
        tasks.process_document.delay(
            document.pk, attached.pk, document.processing_generation
        )
    read.assert_called_once()
    document.refresh_from_db()
    assert (
        document.status,
        document.processing_error,
        document.processed_text,
        document.processed_at,
    ) == ("failed", code, "", None)
    record = next(
        record for record in caplog.records if record.name == processing.__name__
    )
    assert record.document_id == document.pk
    assert record.document_file_id == attached.pk
    assert record.processing_code == code


@pytest.mark.parametrize("kind", ["missing_part", "xml"])
def test_invalid_docx_package(document, kind):
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        if kind == "xml":
            archive.writestr("[Content_Types].xml", "<broken")
    attached = attach(document, output.getvalue(), DOCX_MIME)
    processing.process_document(
        document.pk, attached.pk, document.processing_generation
    )
    document.refresh_from_db()
    assert document.processing_error == "corrupted_file"


def test_pdf_crypto_dependency_failure(document):
    attached = attach(document, pdf_bytes(), "application/pdf")
    with patch.object(
        processing, "PdfReader", side_effect=DependencyError("AES unavailable")
    ):
        processing.process_document(
            document.pk, attached.pk, document.processing_generation
        )
    document.refresh_from_db()
    assert document.processing_error == "encrypted_file"


def test_missing_blob(document):
    attached = attach(document)
    attached.file.storage.delete(attached.file.name)
    processing.process_document(
        document.pk, attached.pk, document.processing_generation
    )
    document.refresh_from_db()
    assert document.status == "failed" and document.processing_error == "file_missing"
    assert not document.processed_text and document.processed_at is None


def test_success_claim_and_storage_independence(document):
    attached = attach(document, b"\xef\xbb\xbf  Hello\r\n\tworld  ")
    before = document.updated_at
    original_read = processing._read_file
    ownership = (
        document.institution_id,
        document.assistant_id,
        document.name,
        document.description,
    )

    def read(current):
        document.refresh_from_db()
        assert document.status == "processing"
        assert document.updated_at > before
        return original_read(current)

    with patch.object(processing, "_read_file", side_effect=read):
        processing.process_document(
            document.pk, attached.pk, document.processing_generation
        )
    claimed_at = document.updated_at
    attached.file.storage.delete(attached.file.name)
    document.refresh_from_db()
    assert document.status == "ready" and document.processed_text == "Hello\nworld"
    assert document.processing_error == "" and document.processed_at is not None
    assert document.updated_at > claimed_at
    assert (
        document.institution_id,
        document.assistant_id,
        document.name,
        document.description,
    ) == ownership


@pytest.mark.django_db(transaction=True)
def test_no_transaction_during_extraction(document):
    attached = attach(document)
    original = processing._extract

    def extract(*args):
        assert not connection.in_atomic_block
        return original(*args)

    with patch.object(processing, "_extract", side_effect=extract):
        processing.process_document(
            document.pk, attached.pk, document.processing_generation
        )


@pytest.mark.parametrize(
    "values",
    [
        {"status": "ready", "processed_text": ""},
        *[
            {"status": status, "processed_text": "text"}
            for status in ["pending", "processing", "failed"]
        ],
        *[
            {
                "status": status,
                "processing_error": "internal_error",
                "processed_text": "text" if status == "ready" else "",
            }
            for status in ["pending", "processing", "ready"]
        ],
    ],
)
def test_database_processing_constraints(document, values):
    with pytest.raises(IntegrityError), transaction.atomic():
        Document.objects.filter(pk=document.pk).update(**values)


@pytest.mark.parametrize(
    "error",
    [RuntimeError("bug"), ValueError("bug"), KeyError("bug"), OSError("parser bug")],
)
def test_unexpected_failure_is_visible(document, error):
    attached = attach(document)
    with patch.object(processing, "_extract", side_effect=error):
        with pytest.raises(type(error)) as caught:
            tasks.process_document.delay(
                document.pk, attached.pk, document.processing_generation
            )
    assert caught.value is error
    document.refresh_from_db()
    assert document.status == "failed" and document.processing_error == "internal_error"
    assert document.processed_text == "" and document.processed_at is None


def test_internal_failure_marking_preserves_original(document):
    attached = attach(document)
    error = RuntimeError("original")
    with (
        patch.object(processing, "_extract", side_effect=error),
        patch.object(processing, "mark_failed", side_effect=RuntimeError("secondary")),
    ):
        with pytest.raises(RuntimeError) as caught:
            processing.process_document(
                document.pk, attached.pk, document.processing_generation
            )
    assert caught.value is error


@pytest.mark.parametrize(
    "failures,attempts,expected", [(2, 3, "ready"), (10, 4, "failed")]
)
def test_storage_retries(document, failures, attempts, expected, settings):
    settings.CELERY_TASK_EAGER_PROPAGATES = False
    attached = attach(document)
    storage = attached.file.storage
    original_open = storage.open
    seen = []

    def open_file(*args, **kwargs):
        document.refresh_from_db()
        assert document.status == "processing" and document.processing_error == ""
        seen.append(1)
        if len(seen) <= failures:
            raise OSError("temporarily offline")
        return original_open(*args, **kwargs)

    with patch.object(storage, "open", side_effect=open_file):
        result = tasks.process_document.apply(
            args=[document.pk, attached.pk, document.processing_generation], throw=False
        )
    assert len(seen) == attempts
    assert tasks.process_document.max_retries == RETRY_POLICY["max_retries"]
    document.refresh_from_db()
    assert document.status == expected
    if expected == "failed":
        assert result.failed()
        with pytest.raises(processing.TransientProcessingError) as caught:
            result.get(propagate=True)
        assert caught.value is result.result
        assert document.processing_error == "storage_unavailable"
        assert document.processed_text == "" and document.processed_at is None
    else:
        assert result.successful() and document.processed_text == "Hello\nworld"


def test_exhausted_failure_marking_preserves_transient(document, settings):
    settings.CELERY_TASK_EAGER_PROPAGATES = False
    attached = attach(document)
    with (
        patch.object(attached.file.storage, "open", side_effect=OSError("offline")),
        patch.object(
            processing, "mark_failed", side_effect=RuntimeError("database unavailable")
        ),
    ):
        result = tasks.process_document.apply(
            args=[document.pk, attached.pk, document.processing_generation], throw=False
        )
    with pytest.raises(processing.TransientProcessingError):
        result.get(propagate=True)


@pytest.mark.parametrize("kind", ["nonexistent", "deleted", "removed", "replaced"])
def test_obsolete_claim(document, kind):
    attached = attach(document)
    document_id, file_id = document.pk, attached.pk
    if kind == "nonexistent":
        document_id += 100000
    elif kind == "deleted":
        document.delete()
    else:
        attached.delete()
        if kind == "replaced":
            attach(document, b"new")
    before = list(Document.objects.values())
    with patch.object(processing, "_read_file") as read:
        processing.process_document(document_id, file_id, 0)
    read.assert_not_called()
    assert list(Document.objects.values()) == before


@pytest.mark.parametrize(
    "state", ["pending", "failed", "ready", "replaced", "deleted", "reset_claimed"]
)
def test_conditional_finalization(document, state):
    attached = attach(document)
    document_id, file_id = document.pk, attached.pk
    _, attempt = processing._claim(document_id, file_id, 0)
    if state == "replaced":
        attached.delete()
        attach(document, b"replacement")
    elif state == "deleted":
        document.delete()
    elif state == "reset_claimed":
        _, generation = processing.reset_for_processing(document_id)
        processing._claim(document_id, file_id, generation)
    else:
        Document.objects.filter(pk=document_id).update(
            status=state, processed_text="new content" if state == "ready" else ""
        )
    before = list(Document.objects.values())
    assert processing._finalize(document_id, file_id, 0, attempt, "stale") == 0
    assert (
        processing.mark_failed(document_id, file_id, 0, attempt, "internal_error") == 0
    )
    assert list(Document.objects.values()) == before


def test_duplicate_execution_converges(document):
    attached = attach(document)
    original = processing._extract
    calls = []

    def extract(*args):
        calls.append(1)
        if len(calls) == 1:
            processing.process_document(
                document.pk, attached.pk, document.processing_generation
            )
        return original(*args)

    with patch.object(processing, "_extract", side_effect=extract):
        processing.process_document(
            document.pk, attached.pk, document.processing_generation
        )
    document.refresh_from_db()
    assert document.status == "ready"
    before = Document.objects.values().get(pk=document.pk)
    processing.process_document(
        document.pk, attached.pk, document.processing_generation
    )
    assert Document.objects.values().get(pk=document.pk) == before
    assert len(calls) == 2


def test_reset_during_extraction_discards_result(document):
    attached = attach(document)

    def extract(*args):
        processing.reset_for_processing(document.pk)
        return "stale"

    with patch.object(processing, "_extract", side_effect=extract):
        processing.process_document(
            document.pk, attached.pk, document.processing_generation
        )
    document.refresh_from_db()
    assert document.status == "pending" and document.processed_text == ""


def test_identical_timestamps_do_not_identify_claims(document):
    attached = attach(document)
    same_time = timezone.now()
    with patch.object(processing.timezone, "now", return_value=same_time):
        _, attempt_a = processing._claim(document.pk, attached.pk, 0)
        file_id, generation = processing.reset_for_processing(document.pk)
        _, attempt_b = processing._claim(document.pk, file_id, generation)
        assert generation == 1 and (attempt_a, attempt_b) == (1, 2)
        document.refresh_from_db()
        assert document.updated_at == same_time
        before = Document.objects.values().get(pk=document.pk)
        assert processing._finalize(document.pk, file_id, 0, attempt_a, "obsolete") == 0
        assert (
            processing.mark_failed(document.pk, file_id, 0, attempt_a, "internal_error")
            == 0
        )
        assert Document.objects.values().get(pk=document.pk) == before
        assert (
            processing._finalize(document.pk, file_id, generation, attempt_b, "current")
            == 1
        )


@pytest.mark.parametrize("fence", ["generation", "attempt"])
def test_each_identity_fence_rejects_success_and_failure(document, fence):
    attached = attach(document)
    _, first_attempt = processing._claim(document.pk, attached.pk, 0)
    _, current_attempt = processing._claim(document.pk, attached.pk, 0)
    # Isolate each equality condition so either fence's removal is detected.
    generation = 1 if fence == "generation" else 0
    attempt = current_attempt if fence == "generation" else first_attempt
    before = Document.objects.values().get(pk=document.pk)
    assert (
        processing._finalize(document.pk, attached.pk, generation, attempt, "stale")
        == 0
    )
    assert (
        processing.mark_failed(
            document.pk, attached.pk, generation, attempt, "internal_error"
        )
        == 0
    )
    assert Document.objects.values().get(pk=document.pk) == before
    assert (
        processing._finalize(document.pk, attached.pk, 0, current_attempt, "current")
        == 1
    )
