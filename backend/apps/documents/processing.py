"""Shared writer for Document processing fields; never writes ownership/metadata.

BK-009 consumes READY processed_text fenced by processing_attempt, without storage.
"""

import codecs
import logging
import re
import unicodedata
from contextlib import nullcontext
from dataclasses import dataclass
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile
from zlib import error as ZlibError

from config.observability.events import (
    bind_context,
    emit,
    exception_fields,
    scoped_context,
)
from config.observability.operations import Stages, retry_pending
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from docx import Document as DocxDocument
from docx.opc.exceptions import PackageNotFoundError
from docx.table import Table
from lxml.etree import XMLSyntaxError
from pypdf import PdfReader, apply_configuration
from pypdf.errors import (
    DependencyError,
    FileNotDecryptedError,
    LimitReachedError,
    ParseError,
    PdfReadError,
)
from pypdf.generic import ArrayObject

from . import indexing
from .chunking import chunk_text
from .limits import (
    MAX_DOCX_EXPANDED_BYTES,
    MAX_DOCX_PART_BYTES,
    MAX_DOCX_PARTS,
    MAX_PDF_PAGE_STREAM_BYTES,
    MAX_PDF_PAGES,
    MAX_PDF_STREAM_BYTES,
    DocumentProcessingError,
    bounded_join,
    check_chunks,
    check_text,
)
from .models import CLEAR_RECOVERY, Chunk, Document, DocumentFile
from .s3_storage import StorageIntegrityError
from .source_storage import is_remote, open_source

logger = logging.getLogger(__name__)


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


@dataclass
class ProcessingPublication:
    status: str = "deferred"


def dispatch_after_commit(
    document_id: int,
    document_file_id: int,
    processing_generation: int,
    *,
    publication: ProcessingPublication | None = None,
):
    """Publication failure leaves committed pending state recoverable via /process/."""

    publication = publication if publication is not None else ProcessingPublication()

    def publish():
        publication.status = "unconfirmed"
        from config.observability.jobs import publish as publish_task

        from .tasks import process_document

        result = publish_task(
            process_document,
            document_id,
            document_file_id,
            processing_generation,
            logger=logger,
            legacy_message=f"Processing publication failed: document_id={document_id} document_file_id={document_file_id}",
            legacy_extra={
                "document_id": document_id,
                "document_file_id": document_file_id,
            },
            document_id=document_id,
            document_file_id=document_file_id,
            processing_generation=processing_generation,
        )

        if result is not None:
            publication.status = "published"

    transaction.on_commit(publish, robust=True)
    return publication


def reset_for_processing(
    document_id: int, *, publication: ProcessingPublication | None = None
):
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
            processing_task_id=None,
            index_status="",
            index_since=None,
            index_revision=0,
            index_claim_token=None,
            updated_at=timezone.now(),
            **CLEAR_RECOVERY,
        )
        dispatch_after_commit(
            document.pk, attached.pk, generation, publication=publication
        )
        return attached.pk, generation


def _claim(
    document_id,
    document_file_id,
    processing_generation,
    recovery_id=None,
    *,
    task_id=None,
    retry_delivery=False,
):
    if recovery_id is not None and task_id is not None and task_id != recovery_id:
        return None
    with transaction.atomic():
        document = (
            Document.objects.select_for_update()
            .only(
                "pk",
                "status",
                "institution_id",
                "processing_generation",
                "processing_attempt",
                "processing_task_id",
                "recovery_kind",
                "recovery_task_id",
            )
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
            return None
        if document.status == Document.Status.PENDING:
            if recovery_id is not None and (
                document.recovery_kind != Document.RecoveryKind.PROCESS
                or str(document.recovery_task_id) != recovery_id
            ):
                return None
        elif task_id is not None:
            # Only a retry or broker redelivery of the running task can reclaim.
            # Null also covers claims started before task identity was recorded.
            if not retry_delivery or document.processing_task_id not in (None, task_id):
                return None
        elif recovery_id is not None:
            return None
        attempt = document.processing_attempt + 1
        Document.objects.filter(pk=document_id).update(
            status=Document.Status.PROCESSING,
            processing_attempt=attempt,
            processing_task_id=task_id,
            updated_at=timezone.now(),
            **CLEAR_RECOVERY,
        )
        attached._clarus_institution_id = document.institution_id
        return attached, attempt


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
        processing_task_id=None,
        processed_text="",
        processing_error=code,
        processed_at=None,
        updated_at=timezone.now(),
    )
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
        processing_task_id=None,
        processed_text=text,
        processing_error="",
        processed_at=now,
        updated_at=now,
        index_status=Document.IndexStatus.PENDING,
        index_since=now,
        index_revision=0,
        index_claim_token=None,
    )
    if changed:
        indexing.dispatch_after_commit(document_id, processing_attempt)
    return changed


def _read_file(attached):
    try:
        stream = open_source(attached, attached._clarus_institution_id)
        if is_remote(attached):
            return stream
        with stream:
            limit = settings.CLARUS_DOCUMENT_FILE_MAX_SIZE
            data = stream.read(limit + 1)
        if len(data) > limit:
            raise DocumentProcessingError("content_too_large")
        return data
    except FileNotFoundError as error:
        raise DocumentProcessingError("file_missing") from error
    except StorageIntegrityError as error:
        raise DocumentProcessingError("corrupted_file") from error
    except OSError as error:
        raise TransientProcessingError("Storage read unavailable") from error


@apply_configuration(
    maximum_declared_stream_length=MAX_PDF_PAGE_STREAM_BYTES,
    array_based_stream_maximum_output_length=MAX_PDF_PAGE_STREAM_BYTES,
    zlib_maximum_output_length=MAX_PDF_PAGE_STREAM_BYTES,
    lzw_maximum_output_length=MAX_PDF_PAGE_STREAM_BYTES,
    run_length_maximum_output_length=MAX_PDF_PAGE_STREAM_BYTES,
    brotli_maximum_output_length=MAX_PDF_PAGE_STREAM_BYTES,
    jbig2_maximum_output_length=MAX_PDF_PAGE_STREAM_BYTES,
    image_maximum_buffer_size=MAX_PDF_PAGE_STREAM_BYTES,
    stream_decoding_work_maximum_length=MAX_PDF_STREAM_BYTES,
    jbig2dec_binary=None,
)
def _extract_pdf(data):
    if isinstance(data, bytes):
        data = BytesIO(data)
    try:
        # Unsupported encryption can fail during reader construction itself.
        try:
            reader = PdfReader(data)
        except (DependencyError, NotImplementedError) as error:
            raise DocumentProcessingError("encrypted_file") from error
        if reader.is_encrypted:
            try:
                decrypted = reader.decrypt("")
            except (DependencyError, NotImplementedError) as error:
                raise DocumentProcessingError("encrypted_file") from error
            if not decrypted:
                raise DocumentProcessingError("encrypted_file")
        if len(reader.pages) > MAX_PDF_PAGES:
            raise DocumentProcessingError("content_too_large")

        def pages():
            total = 0
            for page in reader.pages:
                content = page.get("/Contents")
                page_size = 0
                if content is not None:
                    content = content.get_object()
                    streams = content if isinstance(content, ArrayObject) else [content]
                    for stream in streams:
                        # pypdf's own decoder bounds still apply to each get_data().
                        # Check before combining streams or extracting page text.
                        size = len(stream.get_object().get_data())
                        page_size += size
                        total += size
                        if (
                            page_size > MAX_PDF_PAGE_STREAM_BYTES
                            or total > MAX_PDF_STREAM_BYTES
                        ):
                            raise DocumentProcessingError("content_too_large")
                yield page.extract_text() or ""

        return bounded_join(pages(), "\n\n")
    except (FileNotDecryptedError, DependencyError) as error:
        raise DocumentProcessingError("encrypted_file") from error
    except LimitReachedError as error:
        raise DocumentProcessingError("content_too_large") from error
    except (PdfReadError, ParseError, AttributeError, TypeError, ValueError) as error:
        raise DocumentProcessingError("corrupted_file") from error


def _extract_docx(data):
    if isinstance(data, bytes):
        data = BytesIO(data)
    try:
        with ZipFile(data) as archive:
            parts = archive.infolist()
            if len(parts) > MAX_DOCX_PARTS:
                raise DocumentProcessingError("content_too_large")
            names = [part.filename for part in parts]
            if len(set(names)) != len(names) or any(
                part.flag_bits & 1
                or part.compress_type not in (ZIP_STORED, ZIP_DEFLATED)
                for part in parts
            ):
                raise DocumentProcessingError("corrupted_file")
            if sum(part.file_size for part in parts) > MAX_DOCX_EXPANDED_BYTES or any(
                part.file_size > MAX_DOCX_PART_BYTES for part in parts
            ):
                raise DocumentProcessingError("content_too_large")
            # Verify actual bounded expansion and CRC before python-docx loads
            # the complete package/DOM; never extract members onto the filesystem.
            total = 0
            for part in parts:
                expanded = 0
                with archive.open(part) as stream:
                    while block := stream.read(64 * 1024):
                        expanded += len(block)
                        total += len(block)
                        if (
                            expanded > MAX_DOCX_PART_BYTES
                            or total > MAX_DOCX_EXPANDED_BYTES
                        ):
                            raise DocumentProcessingError("content_too_large")
        # KeyError is the public package/ZIP loading path's missing-part error;
        # ValueError rejects a package whose main part is not a Word document.
        document = DocxDocument(data)
    except (
        PackageNotFoundError,
        BadZipFile,
        EOFError,
        ZlibError,
        XMLSyntaxError,
        KeyError,
        ValueError,
    ) as error:
        raise DocumentProcessingError("corrupted_file") from error

    def blocks():
        for block in document.iter_inner_content():
            if isinstance(block, Table):
                yield bounded_join(
                    (cell.text for row in block.rows for cell in row.cells), "\n"
                )
            else:
                yield block.text

    return bounded_join(blocks(), "\n\n")


def _extract(data, content_type):
    if content_type == "application/pdf":
        return _extract_pdf(data)
    if content_type == "text/plain":
        if isinstance(data, bytes):
            data = BytesIO(data)
        try:
            decoder = codecs.getincrementaldecoder("utf-8-sig")()

            def parts():
                while block := data.read(64 * 1024):
                    yield decoder.decode(block)
                yield decoder.decode(b"", final=True)

            return bounded_join(parts(), "")
        except UnicodeDecodeError as error:
            raise DocumentProcessingError("invalid_encoding") from error
    if (
        content_type
        == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    ):
        return _extract_docx(data)
    raise DocumentProcessingError("unsupported_format")


def process_document(
    document_id: int,
    document_file_id: int,
    processing_generation: int,
    *,
    recovery_id=None,
    task_id=None,
    retry_delivery=False,
):
    with scoped_context(
        document_id=document_id,
        document_file_id=document_file_id,
        processing_generation=processing_generation,
    ):
        stages = Stages()
        result = "unknown"
        failure = None
        state_update = {}
        code = None
        recovery = "none"
        try:
            with stages.stage("claim"):
                claim = _claim(
                    document_id,
                    document_file_id,
                    processing_generation,
                    recovery_id=recovery_id,
                    task_id=task_id,
                    retry_delivery=retry_delivery,
                )
            if claim is None:
                result = "obsolete"
                return
            attached, attempt = claim
            bind_context(
                institution_id=attached._clarus_institution_id,
                processing_attempt=attempt,
            )
            with stages.stage("read"):
                data = _read_file(attached)
            with nullcontext(data) if isinstance(data, bytes) else data:
                with stages.stage("extract"):
                    raw = check_text(_extract(data, attached.content_type))
            with stages.stage("normalize"):
                text = check_text(normalize_text(raw))
                if not text:
                    raise DocumentProcessingError("no_extractable_text")
            with stages.stage("chunk_check"):
                check_chunks(chunk_text(text))
            with stages.stage("finalize"):
                changed = _finalize(
                    document_id, document_file_id, processing_generation, attempt, text
                )
                if not changed:
                    result = "obsolete"
                else:
                    result = "success"
        except TransientProcessingError as error:
            error.processing_attempt = locals().get("attempt")
            failure, code = error, "storage_unavailable"
            exhausted = not retry_pending("apps.documents.tasks.process_document")
            result = "failure" if exhausted else "retry"
            recovery = "reprocess" if exhausted else "retry"
            raise
        except DocumentProcessingError as error:
            failure, code, result, recovery = (
                error,
                error.code,
                "failure",
                "correct_file",
            )
            try:
                changed = mark_failed(
                    document_id,
                    document_file_id,
                    processing_generation,
                    attempt,
                    error.code,
                )
            except Exception as secondary:
                state_update = {
                    "state_update_failed": True,
                    "state_update_exception_type": type(secondary).__name__,
                }
                raise error from secondary
            if not changed:
                result, recovery = "obsolete", "none"
        except Exception as error:
            failure, code, result, recovery = (
                error,
                "internal_error",
                "failure",
                "reprocess",
            )
            if "attempt" in locals():
                try:
                    mark_failed(
                        document_id,
                        document_file_id,
                        processing_generation,
                        attempt,
                        "internal_error",
                    )
                except Exception as secondary:
                    # Primary exception and stage remain authoritative.
                    state_update = {
                        "state_update_failed": True,
                        "state_update_exception_type": type(secondary).__name__,
                    }
            raise
        except BaseException as error:
            failure, result, code = error, "unknown", "interrupted"
            raise
        finally:
            emit(
                "document.processing",
                component="documents",
                outcome=result,
                level="ERROR"
                if result == "failure"
                else "WARNING"
                if result in {"retry", "unknown"}
                else "INFO",
                logger=logger,
                legacy_extra={
                    "document_id": document_id,
                    "document_file_id": document_file_id,
                    "processing_code": code,
                },
                error_code=code,
                recovery=recovery,
                failed_stage=stages.current if failure is not None else None,
                **stages.fields(),
                **state_update,
                **(exception_fields(failure) if failure is not None else {}),
            )
