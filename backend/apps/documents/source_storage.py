"""Document source ownership and the PostgreSQL boundary of S3 operations."""

import logging
from contextlib import contextmanager
from datetime import timedelta
from time import monotonic
from uuid import uuid4

from config.observability.events import emit
from django.core.files.storage import storages
from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import Document, DocumentFile, StorageCleanup
from .s3_storage import KEY, PREFIX, StorageIntegrityError, StorageUnavailable

logger = logging.getLogger(__name__)
UPLOAD_GRACE = timedelta(hours=1)
CLEANUP_BACKOFF = timedelta(minutes=5)


def is_remote(source):
    return source.storage_token is not None or (source.file.name or "").startswith(
        PREFIX
    )


def selected_s3():
    return (
        storages["document_objects"]
        if "document_objects" in storages.backends
        else None
    )


def _required_s3(source):
    storage = selected_s3()
    if storage is None:
        raise StorageUnavailable("Document object backend unavailable.")
    if source.storage_token is None:
        raise StorageIntegrityError("Document object ownership is missing.")
    return storage


@contextmanager
def observe(action, *, institution_id, document_id):
    start = monotonic()
    code = None
    try:
        yield
    except FileNotFoundError:
        code = "file_missing"
        raise
    except StorageIntegrityError:
        code = "corrupted_file"
        raise
    except OSError:
        code = "storage_unavailable"
        raise
    except BaseException:
        code = "internal_error"
        raise
    finally:
        emit(
            "storage.failure" if code else "storage.operation",
            component="documents",
            outcome="failure" if code else "success",
            level="WARNING" if code else "INFO",
            logger=logger,
            storage_action=action,
            duration_ms=(monotonic() - start) * 1000,
            institution_id=institution_id,
            document_id=document_id,
            error_code=code,
        )


def open_source(source, institution_id):
    if not is_remote(source):
        return source.file.open("rb")
    with observe("read", institution_id=institution_id, document_id=source.document_id):
        return _required_s3(source).read(source, institution_id)


def probe_source(source, institution_id):
    if not is_remote(source):
        with source.file.storage.open(source.file.name, "rb"):
            return True
    with observe(
        "probe", institution_id=institution_id, document_id=source.document_id
    ):
        _required_s3(source).probe(source, institution_id)
    return True


def _referenced(key, using):
    return DocumentFile.objects.using(using).filter(file=key).exists()


def attach_remote(source, upload, storage, lock_document, dispatch):
    """Persist a reservation before PUT and consume it with the file binding."""
    document = source.document
    key = f"{PREFIX}{storage.namespace}/{document.institution_id}/{document.pk}/{uuid4().hex}"
    source.file = key
    source.storage_token = uuid4()
    with transaction.atomic(durable=True):
        StorageCleanup.objects.create(
            key=key,
            namespace=storage.namespace,
            token=source.storage_token,
            size=source.size,
            digest=source.storage_sha256,
            institution_id=document.institution_id,
            document_id=document.pk,
            due_at=timezone.now() + UPLOAD_GRACE,
            upload=True,
        )

    with transaction.atomic(durable=True):
        try:
            reservation = StorageCleanup.objects.select_for_update().get(pk=key)
        except StorageCleanup.DoesNotExist:
            raise StorageUnavailable("Document upload reservation expired.") from None
        if reservation.token != source.storage_token or _referenced(
            key, reservation._state.db
        ):
            raise IntegrityError("Document object key is already reserved.")

        with observe(
            "upload", institution_id=document.institution_id, document_id=document.pk
        ):
            storage.put(source, upload)

        locked = lock_document(document)
        if (
            locked.status != Document.Status.PENDING
            or DocumentFile.objects.filter(document=locked).exists()
        ):
            raise IntegrityError("File lifecycle conflict")
        source.save(force_insert=True)
        reservation.delete()
        return dispatch(document.pk, source.pk, locked.processing_generation)


def record_deletion(source, using):
    key = source.file.name or ""
    match = KEY.fullmatch(key)
    institution_id = source.document.institution_id
    if (
        source.storage_token is None
        or match is None
        or match.groups()[1:] != (str(institution_id), str(source.document_id))
    ):
        emit(
            "storage.failure",
            component="documents",
            outcome="failure",
            level="WARNING",
            logger=logger,
            storage_action="cleanup",
            error_code="corrupted_file",
            institution_id=institution_id,
            document_id=source.document_id,
        )
        return
    StorageCleanup.objects.using(using).create(
        key=key,
        namespace=match[1],
        token=source.storage_token,
        size=source.size,
        digest=source.storage_sha256,
        institution_id=institution_id,
        document_id=source.document_id,
        due_at=timezone.now(),
        upload=False,
    )


def _cleanup(storage, key, now):
    with transaction.atomic():
        entry = (
            StorageCleanup.objects.select_for_update(skip_locked=True)
            .filter(
                pk=key,
                namespace=storage.namespace,
                quarantined_at__isnull=True,
                due_at__lte=now,
            )
            .first()
        )
        if entry is None:
            return "skipped"
        try:
            with observe(
                "cleanup",
                institution_id=entry.institution_id,
                document_id=entry.document_id,
            ):
                if _referenced(key, entry._state.db):
                    raise StorageIntegrityError(
                        "Document cleanup key still referenced."
                    )
                storage.remove(entry)
        except FileNotFoundError:
            absent = True
        except StorageIntegrityError:
            entry.quarantined_at = timezone.now()
            entry.save(update_fields=["quarantined_at"])
            return "quarantined"
        except OSError:
            entry.due_at = timezone.now() + CLEANUP_BACKOFF
            entry.save(update_fields=["due_at"])
            return "retry"
        else:
            absent = False
        if entry.upload and (not absent or not entry.absence_seen):
            # Another in-flight PUT may still complete after an absence or DELETE.
            entry.absence_seen = True
            entry.due_at = timezone.now() + UPLOAD_GRACE
            entry.save(update_fields=["absence_seen", "due_at"])
            return "deferred"
        entry.delete()
        return "completed"


def cleanup_sources(*, limit, max_seconds):
    storage = selected_s3()
    if storage is None:
        raise StorageUnavailable("Select the document object backend before cleanup.")
    now = timezone.now()
    deadline = monotonic() + max_seconds
    keys = list(
        StorageCleanup.objects.filter(
            namespace=storage.namespace, quarantined_at__isnull=True, due_at__lte=now
        )
        .order_by("due_at", "pk")
        .values_list("pk", flat=True)[:limit]
    )
    totals = dict(quarantined=0, completed=0, retry=0, skipped=0, deferred=0)
    for key in keys:
        if monotonic() >= deadline:
            break
        try:
            result = _cleanup(storage, key, now)
        except Exception:
            emit(
                "storage.failure",
                component="documents",
                outcome="failure",
                level="WARNING",
                storage_action="cleanup",
                error_code="internal_error",
            )
            StorageCleanup.objects.filter(
                pk=key,
                namespace=storage.namespace,
                due_at__lte=now,
                quarantined_at__isnull=True,
            ).update(due_at=timezone.now() + CLEANUP_BACKOFF)
            result = "retry"
        totals[result] += 1
    return totals
