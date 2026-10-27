"""Shared writer for Document processing fields; never writes ownership/metadata.

BK-009 consumes READY processed_text fenced by processing_attempt, without storage.
"""

import logging
import re
import unicodedata
from io import BytesIO
from zipfile import BadZipFile

from django.db import transaction
from django.utils import timezone
from docx import Document as DocxDocument
from docx.opc.exceptions import PackageNotFoundError
from docx.table import Table
from lxml.etree import XMLSyntaxError
from pypdf import PdfReader
from pypdf.errors import (
    DependencyError,
    FileNotDecryptedError,
    ParseError,
    PdfReadError,
)

from . import indexing
from .models import Chunk, Document, DocumentFile

logger = logging.getLogger(__name__)


class DocumentProcessingError(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


class TransientProcessingError(Exception):
    """Retryable failure at the storage read boundary."""


def normalize_text(raw: str) -> str:
    text = unicodedata.normalize("NFC", raw)
    text = text.replace("\r\n", "\n")
    text = re.sub("[\r\u2028\u2029\v\f]", "\n", text)
    text = "".join(
        char
        for char in text
        if char != "\ufeff" and (unicodedata.category(char) != "Cc" or char in "\n\t")
    )
    lines = []
    for line in text.split("\n"):
        line = "".join(
            " " if char == "\t" or unicodedata.category(char) == "Zs" else char
            for char in line
        )
        lines.append(re.sub(" +", " ", line).strip(" "))
    text = re.sub("\n{3,}", "\n\n", "\n".join(lines)).strip()
    # Removing a control/BOM can bring a base and combining mark together.
    # Restore NFC so that even those inputs remain idempotent.
    return unicodedata.normalize("NFC", text)


def dispatch_after_commit(
    document_id: int, document_file_id: int, processing_generation: int
):
    """Publication failure leaves committed pending state recoverable via /process/."""

    def publish():
        from .tasks import process_document

        try:
            process_document.delay(document_id, document_file_id, processing_generation)
        except Exception:
            logger.exception(
                "Processing publication failed: document_id=%s document_file_id=%s",
                document_id,
                document_file_id,
                extra={
                    "document_id": document_id,
                    "document_file_id": document_file_id,
                },
            )
            raise

    transaction.on_commit(publish, robust=True)


def reset_for_processing(document_id: int):
    with transaction.atomic():
        document = (
            Document.objects.select_for_update()
            .only("pk", "processing_generation")
            .get(pk=document_id)
        )
        attached = DocumentFile.objects.filter(document=document).first()
        if attached is None:
            return None
        generation = document.processing_generation + 1
        Chunk.objects.filter(document_id=document.pk).delete()
        Document.objects.filter(pk=document.pk).update(
            status=Document.Status.PENDING,
            processed_text="",
            processing_error="",
            processed_at=None,
            processing_generation=generation,
            updated_at=timezone.now(),
        )
        dispatch_after_commit(document.pk, attached.pk, generation)
        return attached.pk, generation


def _claim(document_id, document_file_id, processing_generation):
    with transaction.atomic():
        document = (
            Document.objects.select_for_update()
            .only("pk", "status", "processing_generation", "processing_attempt")
            .filter(pk=document_id)
            .first()
        )
        attached = DocumentFile.objects.filter(
            pk=document_file_id, document_id=document_id
        ).first()
        if (
            document is None
            or attached is None
            or document.processing_generation != processing_generation
            or document.status
            not in (Document.Status.PENDING, Document.Status.PROCESSING)
        ):
            _obsolete(document_id, document_file_id)
            return None
        attempt = document.processing_attempt + 1
        Document.objects.filter(pk=document_id).update(
            status=Document.Status.PROCESSING,
            processing_attempt=attempt,
            updated_at=timezone.now(),
        )
        return attached, attempt


def _obsolete(document_id, document_file_id):
    logger.info(
        "Obsolete processing execution: document_id=%s document_file_id=%s",
        document_id,
        document_file_id,
        extra={"document_id": document_id, "document_file_id": document_file_id},
    )


def _current(document_id, document_file_id, processing_generation, processing_attempt):
    # Generation rejects old dispatches/retries; attempt rejects superseded claims.
    return Document.objects.filter(
        pk=document_id,
        file__pk=document_file_id,
        status=Document.Status.PROCESSING,
        processing_generation=processing_generation,
        processing_attempt=processing_attempt,
    )


def mark_failed(
    document_id, document_file_id, processing_generation, processing_attempt, code
):
    changed = _current(
        document_id, document_file_id, processing_generation, processing_attempt
    ).update(
        status=Document.Status.FAILED,
        processed_text="",
        processing_error=code,
        processed_at=None,
        updated_at=timezone.now(),
    )
    if not changed:
        _obsolete(document_id, document_file_id)
    return changed


@transaction.atomic
def _finalize(
    document_id, document_file_id, processing_generation, processing_attempt, text
):
    now = timezone.now()
    changed = _current(
        document_id, document_file_id, processing_generation, processing_attempt
    ).update(
        status=Document.Status.READY,
        processed_text=text,
        processing_error="",
        processed_at=now,
        updated_at=now,
    )
    if not changed:
        _obsolete(document_id, document_file_id)
    else:
        indexing.dispatch_after_commit(document_id, processing_attempt)
    return changed


def _read_file(attached):
    try:
        with attached.file.open("rb") as stream:
            return stream.read()
    except FileNotFoundError as error:
        raise DocumentProcessingError("file_missing") from error
    except OSError as error:
        raise TransientProcessingError("Storage read unavailable") from error


def _extract_pdf(data):
    try:
        # Unsupported encryption can fail during reader construction itself.
        try:
            reader = PdfReader(BytesIO(data))
        except (DependencyError, NotImplementedError) as error:
            raise DocumentProcessingError("encrypted_file") from error
        if reader.is_encrypted:
            try:
                decrypted = reader.decrypt("")
            except (DependencyError, NotImplementedError) as error:
                raise DocumentProcessingError("encrypted_file") from error
            if not decrypted:
                raise DocumentProcessingError("encrypted_file")
        return "\n\n".join(page.extract_text() or "" for page in reader.pages)
    except (FileNotDecryptedError, DependencyError) as error:
        raise DocumentProcessingError("encrypted_file") from error
    except (PdfReadError, ParseError) as error:
        raise DocumentProcessingError("corrupted_file") from error


def _extract_docx(data):
    try:
        # KeyError is the public package/ZIP loading path's missing-part error;
        # ValueError rejects a package whose main part is not a Word document.
        document = DocxDocument(BytesIO(data))
    except (
        PackageNotFoundError,
        BadZipFile,
        XMLSyntaxError,
        KeyError,
        ValueError,
    ) as error:
        raise DocumentProcessingError("corrupted_file") from error
    blocks = []
    for block in document.iter_inner_content():
        if isinstance(block, Table):
            blocks.append(
                "\n".join(cell.text for row in block.rows for cell in row.cells)
            )
        else:
            blocks.append(block.text)
    return "\n\n".join(blocks)


def _extract(data, content_type):
    if content_type == "application/pdf":
        return _extract_pdf(data)
    if content_type == "text/plain":
        try:
            return data.decode("utf-8-sig")
        except UnicodeDecodeError as error:
            raise DocumentProcessingError("invalid_encoding") from error
    if (
        content_type
        == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    ):
        return _extract_docx(data)
    raise DocumentProcessingError("unsupported_format")


def process_document(
    document_id: int, document_file_id: int, processing_generation: int
):
    claim = _claim(document_id, document_file_id, processing_generation)
    if claim is None:
        return
    attached, attempt = claim
    try:
        text = normalize_text(_extract(_read_file(attached), attached.content_type))
        if not text:
            raise DocumentProcessingError("no_extractable_text")
        _finalize(document_id, document_file_id, processing_generation, attempt, text)
    except TransientProcessingError as error:
        # Internal attempt context only; never passed through the Celery payload.
        error.processing_attempt = attempt
        raise
    except DocumentProcessingError as error:
        mark_failed(
            document_id, document_file_id, processing_generation, attempt, error.code
        )
        logger.warning(
            "Document processing failed: document_id=%s document_file_id=%s code=%s",
            document_id,
            document_file_id,
            error.code,
            exc_info=True,
            extra={
                "document_id": document_id,
                "document_file_id": document_file_id,
                "processing_code": error.code,
            },
        )
    except Exception:
        try:
            mark_failed(
                document_id,
                document_file_id,
                processing_generation,
                attempt,
                "internal_error",
            )
        except Exception:
            logger.exception(
                "Unable to mark internal failure: document_id=%s document_file_id=%s",
                document_id,
                document_file_id,
            )
        raise
