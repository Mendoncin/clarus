"""BK-021 UP-02: safe synthetic boundaries; zero embedding calls on rejection."""

from io import BytesIO
from unittest.mock import Mock
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from apps.documents import indexing, processing, tasks
from apps.documents.chunking import chunk_text
from apps.documents.limits import (
    MAX_DOCUMENT_CHUNKS,
    MAX_DOCX_PART_BYTES,
    MAX_PDF_PAGE_STREAM_BYTES,
    MAX_TEXT_CHARS,
    DocumentProcessingError,
)
from apps.documents.models import Chunk
from docx import Document as DocxDocument
from pypdf import PdfWriter

from .test_document_processing import DOCX_MIME, attach, docx_bytes, pdf_bytes
from .test_document_processing import document as document_fixture
from .test_documents import assistant as assistant_fixture
from .test_indexing import chunk, ready, vector

assistant = assistant_fixture
document = document_fixture
pytestmark = pytest.mark.django_db


def test_approved_limits_are_fixed():
    from apps.documents import limits

    assert limits.MAX_TEXT_CHARS == 2_000_000
    assert limits.MAX_PDF_PAGES == 500
    assert limits.MAX_DOCUMENT_CHUNKS == 1_500


@pytest.fixture
def embeddings(monkeypatch):
    fake = Mock(side_effect=lambda texts: [vector() for _ in texts])
    monkeypatch.setattr(indexing, "embed_texts", fake)
    return fake


def reject(document, embeddings, data, mime="text/plain"):
    attached = attach(document, data, mime)
    # Exercise the real Celery adapter. This permanent failure must never retry.
    tasks.process_document.apply(
        args=(document.pk, attached.pk, document.processing_generation), throw=True
    )
    document.refresh_from_db()
    assert document.status == "failed"
    assert document.processing_error == "content_too_large"
    assert document.processed_text == "" and document.processed_at is None
    assert not document.chunks.exists()
    embeddings.assert_not_called()
    return attached


@pytest.mark.parametrize(
    "size", [MAX_TEXT_CHARS - 1, MAX_TEXT_CHARS, MAX_TEXT_CHARS + 1]
)
def test_extracted_character_boundary_unicode(size):
    # Count code points, not UTF-8 bytes. Isolate this independent bound from chunks.
    text = "é" * size
    if size > MAX_TEXT_CHARS:
        with pytest.raises(DocumentProcessingError, match="content_too_large"):
            processing._extract(text.encode(), "text/plain")
    else:
        assert processing._extract(text.encode(), "text/plain") == text
        assert processing.normalize_text(text) == text


def test_character_limit_zero_embeddings_and_reprocessing(document, embeddings):
    reject(document, embeddings, b"x" * (MAX_TEXT_CHARS + 1))
    processing.reset_for_processing(document.pk)
    document.refresh_from_db()
    tasks.process_document.apply(
        args=(document.pk, document.file.pk, document.processing_generation), throw=True
    )
    document.refresh_from_db()
    assert document.processing_error == "content_too_large"
    embeddings.assert_not_called()


@pytest.mark.parametrize("pages", [499, 500, 501])
def test_pdf_page_boundary(document, embeddings, pages):
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=20, height=20)
    output = BytesIO()
    writer.write(output)
    if pages > 500:
        reject(document, embeddings, output.getvalue(), "application/pdf")
    else:
        assert processing._extract_pdf(output.getvalue()).strip() == ""
        embeddings.assert_not_called()


def test_pdf_page_overflow_precedes_extraction(monkeypatch):
    page = Mock()
    monkeypatch.setattr(
        processing,
        "PdfReader",
        Mock(return_value=Mock(is_encrypted=False, pages=[page] * 501)),
    )
    with pytest.raises(DocumentProcessingError, match="content_too_large"):
        processing._extract_pdf(b"synthetic")
    page.extract_text.assert_not_called()


def test_pdf_expansion_guard_zero_embeddings(document, embeddings):
    from pypdf import PdfReader
    from pypdf.generic import DecodedStreamObject, NameObject

    reader = PdfReader(BytesIO(pdf_bytes()))
    stream = DecodedStreamObject()
    # Harmless whitespace compresses heavily; no hostile executable content.
    stream.set_data(b" " * (MAX_PDF_PAGE_STREAM_BYTES + 1))
    reader.pages[0][NameObject("/Contents")] = stream.flate_encode()
    writer = PdfWriter()
    writer.add_page(reader.pages[0])
    output = BytesIO()
    writer.write(output)
    reject(document, embeddings, output.getvalue(), "application/pdf")


def test_docx_normal_and_near_character_limit():
    assert processing._extract_docx(docx_bytes()) == "Before\n\nA\nB\nC\nD\n\nAfter"
    doc = DocxDocument()
    doc.add_paragraph("é" * MAX_TEXT_CHARS)
    output = BytesIO()
    doc.save(output)
    assert len(processing._extract_docx(output.getvalue())) == MAX_TEXT_CHARS


def test_docx_expanded_text_zero_embeddings(document, embeddings):
    doc = DocxDocument()
    doc.add_paragraph("x" * (MAX_TEXT_CHARS + 1))
    output = BytesIO()
    doc.save(output)
    assert len(output.getvalue()) < MAX_TEXT_CHARS
    reject(document, embeddings, output.getvalue(), DOCX_MIME)


def test_docx_zip_expansion_rejected_before_parser(document, embeddings, monkeypatch):
    output = BytesIO()
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", b" " * (MAX_DOCX_PART_BYTES + 1))
    parser = Mock(side_effect=AssertionError("Must not parse oversized ZIP"))
    monkeypatch.setattr(processing, "DocxDocument", parser)
    reject(document, embeddings, output.getvalue(), DOCX_MIME)
    parser.assert_not_called()


def test_docx_suspicious_duplicate_parts():
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        archive.writestr("word/document.xml", "safe")
        with pytest.warns(UserWarning, match="Duplicate"):
            archive.writestr("word/document.xml", "different")
    with pytest.raises(DocumentProcessingError, match="corrupted_file"):
        processing._extract_docx(output.getvalue())


@pytest.mark.parametrize(
    "mime,data", [(DOCX_MIME, b"PK broken"), ("application/pdf", b"%PDF-broken")]
)
def test_malformed_controlled_no_embeddings(document, embeddings, mime, data):
    attached = attach(document, data, mime)
    tasks.process_document.apply(args=(document.pk, attached.pk, 0), throw=True)
    document.refresh_from_db()
    assert document.status == "failed" and document.processing_error == "corrupted_file"
    embeddings.assert_not_called()


@pytest.mark.parametrize("count", [1499, 1500, 1501])
def test_chunk_boundary_before_embeddings(document, embeddings, count):
    # Unbroken text gives the deterministic 1500/200 splitting boundary.
    text = "x" * (1500 + (count - 1) * 1300)
    assert len(chunk_text(text)) == count
    ready(document, text)
    old = chunk(document)
    if count > MAX_DOCUMENT_CHUNKS:
        with pytest.raises(DocumentProcessingError, match="content_too_large"):
            indexing.index_document(document.pk, 1)
        embeddings.assert_not_called()
        document.refresh_from_db()
        assert (
            document.status == "failed"
            and document.processing_error == "content_too_large"
        )
        assert not Chunk.objects.filter(pk=old.pk).exists()
    else:
        indexing.index_document(document.pk, 1)
        assert document.chunks.count() == count
        assert len(embeddings.call_args.args[0]) == count


def test_processing_rejects_chunk_count_before_index_dispatch(
    document, embeddings, monkeypatch
):
    publish = Mock()
    monkeypatch.setattr(indexing, "dispatch_after_commit", publish)
    reject(document, embeddings, b"x" * (1500 + 1500 * 1300))
    publish.assert_not_called()


def test_direct_legacy_reindex_text_limit_and_stale_fence(document, embeddings):
    ready(document, "x" * (MAX_TEXT_CHARS + 1), attempt=2)
    old = chunk(document)
    indexing.index_document(document.pk, 1)
    assert document.chunks.get().pk == old.pk
    with pytest.raises(DocumentProcessingError, match="content_too_large"):
        indexing.index_document(document.pk, 2)
    embeddings.assert_not_called()


def test_valid_document_processing_and_atomic_index(document, embeddings):
    attached = attach(document, "Texto legítimo Unicode".encode())
    processing.process_document(document.pk, attached.pk, 0)
    document.refresh_from_db()
    assert document.status == "ready"
    indexing.index_document(document.pk, document.processing_attempt)
    assert document.chunks.get().text == "Texto legítimo Unicode"
    assert embeddings.call_count == 1


def test_docx_malformed_deflate_is_controlled():
    output = BytesIO()
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", b"small synthetic XML")
    data = bytearray(output.getvalue())
    with ZipFile(BytesIO(data)) as archive:
        info = archive.infolist()[0]
        offset = info.header_offset + 30 + len(info.filename.encode()) + len(info.extra)
    data[offset : offset + 2] = b"\xff\xff"
    with pytest.raises(DocumentProcessingError, match="corrupted_file"):
        processing._extract_docx(bytes(data))
