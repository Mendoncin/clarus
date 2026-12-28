"""PostgreSQL recovery intents for document extraction and indexing."""

import time
from dataclasses import dataclass
from datetime import timedelta
from hashlib import sha256
from uuid import UUID, uuid4

from config.observability.events import emit, exception_fields, scoped_context
from django.db import transaction
from django.db.models import Exists, F, OuterRef, Q
from django.db.models.functions import Coalesce, Greatest
from django.utils import timezone
from redis.exceptions import OutOfMemoryError

from apps.institutions.models import Institution

from .models import CLEAR_RECOVERY, Chunk, Document, DocumentFile
from .s3_storage import StorageIntegrityError
from .source_storage import probe_source


@dataclass(frozen=True)
class Policy:
    pending_seconds: int = 180
    index_seconds: int = 180
    interval_seconds: int = 30
    alert_seconds: int = 600
    max_recoveries: int = 3
    limit: int = 25
    institution_limit: int = 5
    lease_seconds: int = 60
    backoff_seconds: int = 5
    max_backoff_seconds: int = 120
    max_seconds: int = 45

    def __post_init__(self):
        for name, value in vars(self).items():
            if type(value) is not int or not 1 <= value <= 86400:
                raise ValueError(f"{name} must be an integer between 1 and 86400")
        if self.alert_seconds < max(self.pending_seconds, self.index_seconds):
            raise ValueError("alert_seconds must cover both recovery thresholds")
        if self.institution_limit > self.limit:
            raise ValueError("institution_limit must not exceed limit")
        if self.lease_seconds <= self.max_seconds:
            raise ValueError("lease_seconds must exceed the command budget")
        if self.backoff_seconds > self.max_backoff_seconds:
            raise ValueError("backoff_seconds must not exceed max_backoff_seconds")


@dataclass(frozen=True)
class Intent:
    document_id: int
    institution_id: int
    kind: str
    task_id: str
    lease: UUID
    args: tuple
    failures: int


def report(outcome, *, code=None, document=None, task_id=None):
    emit(
        "document.reconciliation",
        component="documents",
        outcome=outcome,
        level="WARNING" if outcome in {"retry", "failure", "rejected"} else "INFO",
        error_code=code,
        document_id=document.pk if document else None,
        institution_id=document.institution_id if document else None,
        task_id=task_id,
    )


def _age(candidate, seconds):
    return candidate <= timezone.now() - timedelta(seconds=seconds)


def _eligible_work(documents, policy, now, *, alert=False):
    pending_seconds = policy.alert_seconds if alert else policy.pending_seconds
    index_seconds = policy.alert_seconds if alert else policy.index_seconds
    pending = Q(
        status=Document.Status.PENDING,
        file__isnull=False,
        updated_at__lte=now - timedelta(seconds=pending_seconds),
        file__created_at__lte=now - timedelta(seconds=pending_seconds),
    ) & ~Q(file__file="")
    index = Q(
        status=Document.Status.READY,
        index_status=Document.IndexStatus.PENDING,
        index_since__lte=now - timedelta(seconds=index_seconds),
        processed_at__isnull=False,
    ) & ~Exists(Chunk.objects.filter(document_id=OuterRef("pk")))
    return documents.filter(pending | index)


def candidates(documents, policy, now):
    due = Q(recovery_due_at__isnull=True) | Q(recovery_due_at__lte=now)
    return (
        _eligible_work(documents, policy, now)
        .filter(
            due,
            Q(recovery_kind="") | Q(recovery_published=True),
            recovery_count__lt=policy.max_recoveries,
        )
        .annotate(
            work_since=Greatest(
                Coalesce("recovery_due_at", "created_at"),
                Coalesce("index_since", "created_at"),
                Coalesce("file__created_at", "created_at"),
            )
        )
        .order_by("work_since", "pk")
    )


def _source(document):
    return (
        DocumentFile.objects.filter(document_id=document.pk)
        .only(
            "pk",
            "document_id",
            "file",
            "created_at",
            "storage_token",
            "storage_sha256",
            "size",
        )
        .first()
    )


def _source_error(source, institution_id):
    try:
        if not probe_source(source, institution_id):
            return "file_missing"
    except FileNotFoundError:
        return "file_missing"
    except StorageIntegrityError:
        return "corrupted_file"
    except OSError:
        return "storage_unavailable"
    except Exception:
        return "internal_error"
    return None


def _identity(doc, source):
    fields = (
        doc.pk,
        doc.institution_id,
        doc.processing_generation,
        doc.processing_attempt,
        doc.index_revision,
        source.pk,
        source.file.name,
        source.storage_token,
        source.storage_sha256,
        source.size,
    )
    return sha256(repr(fields).encode()).hexdigest()


def _holds_slot():
    # A blocked intent releases its slot only if no copy of its current task
    # can still be claimed. Dispatched copies stay valid and stay counted.
    return Q(recovery_exhausted_at=None) & (
        Q(source_block="") | Q(recovery_dispatched=True)
    )


def _full(tenant, policy):
    return (
        Document.objects.filter(_holds_slot(), institution_id=tenant)
        .exclude(recovery_kind="")
        .count()
        >= policy.institution_limit
    )


def _block(doc, source, error, policy, now):
    from .processing import _claim, mark_failed

    identity = _identity(doc, source)
    first = doc.source_absent_since if identity == doc.source_identity else None
    window = timedelta(seconds=policy.alert_seconds)
    if error == "corrupted_file" or (
        error == "file_missing" and first and now >= first + window
    ):
        claim = _claim(doc.pk, source.pk, doc.processing_generation)
        if claim:
            mark_failed(doc.pk, source.pk, doc.processing_generation, claim[1], error)
        return
    if error == "file_missing" and not first:
        first = now
    Document.objects.filter(pk=doc.pk).update(
        source_block=error,
        source_identity=identity,
        source_absent_since=first,
        recovery_lease=None,
        recovery_due_at=now + window,
    )


def _stage(document_id, institution_id, policy):
    snapshot = Document.objects.filter(
        pk=document_id, institution_id=institution_id
    ).first()
    if snapshot is None:
        return None
    source = _source(snapshot) if snapshot.status == Document.Status.PENDING else None
    source_error = _source_error(source, institution_id) if source is not None else None

    with transaction.atomic():
        institution = (
            Institution.objects.select_for_update(no_key=True, skip_locked=True)
            .filter(pk=institution_id, is_active=True)
            .first()
        )
        if institution is None:
            return None
        document = (
            Document.objects.select_for_update(skip_locked=True)
            .filter(pk=document_id, institution_id=institution.pk)
            .filter(Q(recovery_kind="") | Q(recovery_published=True))
            .first()
        )
        if document is None:
            return None
        now = timezone.now()
        if (
            document.recovery_count >= policy.max_recoveries
            or (document.recovery_due_at and document.recovery_due_at > now)
            or (document.recovery_kind and not document.recovery_published)
        ):
            return None
        kind = None
        if document.status == Document.Status.PENDING and source:
            current = _source(document)
            if (
                current is None
                or _identity(document, current) != _identity(snapshot, source)
                or not _age(
                    max(current.created_at, document.updated_at), policy.pending_seconds
                )
            ):
                return None
            if source_error:
                _block(document, current, source_error, policy, now)
                return document, source_error
            kind = Document.RecoveryKind.PROCESS
        elif (
            document.status == Document.Status.READY
            and document.index_status == Document.IndexStatus.PENDING
            and document.index_since
            and document.processed_at
            and _age(document.index_since, policy.index_seconds)
            and not document.chunks.exists()
        ):
            kind = Document.RecoveryKind.INDEX
        if kind is None:
            return None
        if (
            not document.recovery_kind
            or document.recovery_exhausted_at
            or (document.source_block and not document.recovery_dispatched)
        ) and _full(institution_id, policy):
            if document.source_block:
                Document.objects.filter(pk=document.pk).update(
                    source_absent_since=None,
                    source_identity="",
                    source_block="capacity",
                    recovery_due_at=now + timedelta(seconds=policy.interval_seconds),
                )
            return None

        # Age cannot distinguish a lost delivery from a queued one. Publish a
        # copy of the same work and keep previously accepted copies claimable.
        task_id = document.recovery_task_id if document.recovery_kind == kind else None
        Document.objects.filter(pk=document.pk).update(
            **(
                CLEAR_RECOVERY
                | {
                    "recovery_kind": kind,
                    "recovery_task_id": task_id or uuid4(),
                    # Copies of a kept identity remain claimable.
                    "recovery_dispatched": bool(task_id)
                    and document.recovery_dispatched,
                    "recovery_due_at": now,
                    "recovery_count": F("recovery_count") + 1,
                }
            )
        )
    return document, None


def _lease(document_id, policy):
    with transaction.atomic():
        now = timezone.now()
        doc = (
            Document.objects.select_for_update(of=("self",), skip_locked=True)
            .filter(
                pk=document_id,
                institution__is_active=True,
                recovery_published=False,
                recovery_due_at__lte=now,
            )
            .exclude(recovery_kind="")
            .first()
        )
        if doc is None:
            return None
        if (
            doc.recovery_kind == Document.RecoveryKind.PROCESS
            and doc.status == Document.Status.PENDING
        ):
            source = _source(doc)
            args = (
                (
                    doc.pk,
                    source.pk,
                    doc.processing_generation,
                    str(doc.recovery_task_id),
                )
                if source is not None and source.file.name
                else ()
            )
        elif (
            doc.recovery_kind == Document.RecoveryKind.INDEX
            and doc.status == Document.Status.READY
            and doc.index_status == Document.IndexStatus.PENDING
            and not doc.chunks.exists()
        ):
            args = (doc.pk, doc.processing_attempt, doc.index_revision)
        else:
            args = ()
        if not args:
            Document.objects.filter(pk=doc.pk).update(**CLEAR_RECOVERY)
            return None
        lease = uuid4()
        Document.objects.filter(pk=doc.pk).update(
            recovery_lease=lease,
            recovery_due_at=now + timedelta(seconds=policy.lease_seconds),
        )
        return Intent(
            doc.pk,
            doc.institution_id,
            doc.recovery_kind,
            str(doc.recovery_task_id),
            lease,
            args,
            doc.recovery_publish_failures,
        )


def _recheck_remote_intent(intent, policy):
    if intent.kind != Document.RecoveryKind.PROCESS:
        return None
    source = DocumentFile.objects.filter(
        pk=intent.args[1],
        document_id=intent.document_id,
        document__institution_id=intent.institution_id,
    ).first()
    if source is None:
        return "stale"
    snapshot = Document.objects.filter(
        pk=intent.document_id, recovery_lease=intent.lease
    ).first()
    if snapshot is None:
        return "stale"
    error = _source_error(source, intent.institution_id)
    with transaction.atomic():
        if (
            not Institution.objects.select_for_update(no_key=True, skip_locked=True)
            .filter(pk=intent.institution_id, is_active=True)
            .first()
        ):
            return "busy"
        doc = (
            Document.objects.select_for_update(skip_locked=True)
            .filter(
                pk=intent.document_id,
                institution_id=intent.institution_id,
                status=Document.Status.PENDING,
                processing_generation=intent.args[2],
                recovery_lease=intent.lease,
                recovery_task_id=intent.task_id,
                recovery_due_at__gt=timezone.now(),
            )
            .first()
        )
        if not doc:
            return "stale"
        current = _source(doc)
        if not current or _identity(doc, current) != _identity(snapshot, source):
            return "stale"
        now = timezone.now()
        if error:
            _block(doc, current, error, policy, now)
            report("rejected", code=error, document=doc, task_id=intent.task_id)
        elif doc.source_block:
            if not doc.recovery_dispatched and _full(doc.institution_id, policy):
                Document.objects.filter(pk=doc.pk).update(
                    source_absent_since=None,
                    source_identity="",
                    source_block="capacity",
                    recovery_lease=None,
                    recovery_due_at=now + timedelta(seconds=policy.interval_seconds),
                )
                return "capacity"
            Document.objects.filter(pk=doc.pk).update(
                source_block="", source_identity="", source_absent_since=None
            )
        if not error:
            # Recorded under the lease before broker I/O: an ambiguous or lost
            # publication still counts as a possibly claimable copy.
            Document.objects.filter(pk=doc.pk).update(recovery_dispatched=True)
    return error


def _release_busy(intent, policy):
    """Return an unused lease so the next cycle can retry a busy institution.

    Nothing reached the broker under this lease. Identity, budget, failures and
    the dispatched marker stay as they are, and a newer lease is never touched.
    """
    with transaction.atomic():
        doc = (
            Document.objects.select_for_update(skip_locked=True)
            .filter(
                pk=intent.document_id,
                recovery_task_id=intent.task_id,
                recovery_lease=intent.lease,
                recovery_published=False,
            )
            .first()
        )
        if doc is None:
            return None
        Document.objects.filter(pk=doc.pk).update(
            recovery_lease=None,
            recovery_due_at=timezone.now() + timedelta(seconds=policy.backoff_seconds),
        )
    return "busy"


def _publish(intent, policy):
    from .tasks import index_document, process_document

    if transaction.get_connection().in_atomic_block:
        raise RuntimeError("Recovery publication requires a committed lease")
    error = _recheck_remote_intent(intent, policy)
    if error == "stale":
        return None
    if error == "busy":
        return _release_busy(intent, policy)
    if error:
        return error
    task = (
        process_document
        if intent.kind == Document.RecoveryKind.PROCESS
        else index_document
    )
    with scoped_context(
        institution_id=intent.institution_id, document_id=intent.document_id
    ):
        try:
            task.apply_async(args=intent.args, task_id=intent.task_id, retry=False)
        except Exception as error:
            code = (
                "broker_oom"
                if any(
                    isinstance(exc, OutOfMemoryError)
                    for exc in (error, error.__cause__, error.__context__)
                )
                else "publish_failed"
            )
            delay = min(
                policy.backoff_seconds * 2 ** min(intent.failures, 20),
                policy.max_backoff_seconds,
            )
            fields = {
                "recovery_publish_failures": F("recovery_publish_failures") + 1,
            }
            emit(
                "document.reconciliation",
                component="documents",
                outcome="retry",
                level="WARNING",
                error_code=code,
                task_id=intent.task_id,
                **exception_fields(error),
            )
            published = False
        else:
            published = True
            delay = (
                policy.pending_seconds
                if intent.kind == Document.RecoveryKind.PROCESS
                else policy.index_seconds
            )
            fields = {"recovery_published": True}
            report("published", task_id=intent.task_id)

        # Worker claims may already have retired this intent. Expired leases
        # cannot change a newer claimant's state. Broker I/O is outside the lock.
        Document.objects.filter(
            pk=intent.document_id,
            recovery_task_id=intent.task_id,
            recovery_lease=intent.lease,
        ).update(
            recovery_lease=None,
            recovery_due_at=timezone.now() + timedelta(seconds=delay),
            **fields,
        )
        return published


def _mark_exhausted(documents, policy, now):
    with transaction.atomic():
        exhausted = list(
            documents.select_for_update(of=("self",), skip_locked=True)
            .filter(recovery_exhausted_at__isnull=True)
            .order_by("recovery_due_at", "pk")[: policy.limit]
        )
        Document.objects.filter(pk__in=[document.pk for document in exhausted]).update(
            recovery_exhausted_at=now
        )
    for document in exhausted:
        report(
            "rejected",
            code="recovery_exhausted",
            document=document,
            task_id=str(document.recovery_task_id)
            if document.recovery_task_id
            else None,
        )
    return len(exhausted)


def run(policy, *, institution_id=None, dry_run=False):
    deadline = time.monotonic() + policy.max_seconds
    documents = Document.objects.all()
    if institution_id is not None:
        documents = documents.filter(institution_id=institution_id)
    active = documents.filter(institution__is_active=True)
    now = timezone.now()
    old = now - timedelta(seconds=policy.alert_seconds)
    exhausted = (
        _eligible_work(active, policy, now)
        .filter(recovery_count__gte=policy.max_recoveries)
        .filter(
            Q(recovery_kind="") | Q(recovery_published=True, recovery_due_at__lte=now)
        )
    )
    stale = active.filter(
        Q(status=Document.Status.PROCESSING, updated_at__lte=old)
        | Q(
            status=Document.Status.READY,
            index_status=Document.IndexStatus.RUNNING,
            index_since__lte=old,
        )
    ).count()
    old_pending = _eligible_work(active, policy, now, alert=True).count()
    legacy_index = (
        active.filter(
            status=Document.Status.READY, index_status="", updated_at__lte=old
        )
        .filter(~Exists(Chunk.objects.filter(document_id=OuterRef("pk"))))
        .count()
    )
    retry = (
        active.filter(recovery_due_at__lte=now, recovery_published=False)
        .exclude(recovery_kind="")
        .order_by("recovery_due_at", "pk")
    )
    fresh = candidates(active, policy, now)
    source_total = {
        "internal_error": "internal_errors",
        "capacity": "capacity_deferred",
        "busy": "lease_released",
        "file_missing": "missing_source",
        "storage_unavailable": "unavailable_source",
        "corrupted_file": "invalid_source",
    }
    totals = {
        "eligible": fresh.count(),
        "publication_due": retry.count(),
        "exhausted": exhausted.count(),
        "newly_exhausted": 0,
        "stale_running": stale,
        "old_pending": old_pending,
        "legacy_index_unverified": legacy_index,
        "staged": 0,
        "published": 0,
        "publication_failed": 0,
        **dict.fromkeys(source_total.values(), 0),
    }
    report("started")
    if old_pending or stale or legacy_index:
        report("rejected", code="recovery_overdue")
    if dry_run:
        return totals

    totals["newly_exhausted"] = _mark_exhausted(exhausted, policy, now)
    remaining = policy.limit
    per_institution = {}
    attempted = set()
    # Retry committed outstanding work first, ordered by due date. Broker
    # failures move deadlines forward, so one poisoned intent cannot own the head.
    for source, stage in ((retry, False), (fresh, True)):
        for pk, tenant in source.values_list("pk", "institution_id").iterator(
            chunk_size=policy.limit
        ):
            if remaining <= 0 or time.monotonic() >= deadline:
                break
            if (
                pk in attempted
                or per_institution.get(tenant, 0) >= policy.institution_limit
            ):
                continue
            attempted.add(pk)
            try:
                if stage:
                    report("started", code="recovery_candidate")
                    staged = _stage(pk, tenant, policy)
                    if staged is None:
                        continue
                    document, error = staged
                    if error:
                        totals[source_total[error]] += 1
                        report("rejected", code=error, document=document)
                        continue
                    totals["staged"] += 1
                    remaining -= 1
                    per_institution[tenant] = per_institution.get(tenant, 0) + 1
                    report("success", code="recovery_staged", document=document)
                intent = _lease(pk, policy)
                if intent is not None:
                    published = _publish(intent, policy)
                    if published is None:
                        continue
                    if isinstance(published, str):
                        totals[source_total[published]] += 1
                    else:
                        if not stage:
                            remaining -= 1
                            per_institution[tenant] = per_institution.get(tenant, 0) + 1
                        totals["published" if published else "publication_failed"] += 1
            except Exception:
                totals["internal_errors"] += 1
                report("failure", code="internal_error")
                active.filter(
                    Q(recovery_due_at=None) | Q(recovery_due_at__lte=now),
                    pk=pk,
                    recovery_lease=None,
                ).update(
                    recovery_due_at=timezone.now()
                    + timedelta(seconds=policy.interval_seconds)
                )
    report("success")
    return totals
