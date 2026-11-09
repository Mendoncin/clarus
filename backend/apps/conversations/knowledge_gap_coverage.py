"""Independent global capture history. No question/mark/failure queries.

Lock order: Institution (if relevant), then the global advisory transaction lock.
Transitions take ONLY the global lock; no provider call runs under either lock.
"""

from datetime import UTC, datetime, timedelta

from django.conf import settings
from django.db import connection, transaction
from django.db.models import Max, Min, Q
from django.utils import timezone

from .knowledge_gap_domains import TAXONOMY_VERSION
from .models import KnowledgeGapCaptureInterval


def coverage_lock():
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s, %s)", [190019, 1])


def runtime_configuration():
    from .knowledge_gap_retention import retention_days

    published, unpublished = retention_days()
    from .knowledge_gap_configuration import capture_digest

    if settings.CLARUS_KNOWLEDGE_CAPTURE_ENABLED is True:
        from .knowledge_gap_retention import validate_cohort_retention

        validate_cohort_retention()

    revision = settings.CLARUS_KNOWLEDGE_CAPTURE_REVISION
    enabled = settings.CLARUS_KNOWLEDGE_CAPTURE_ENABLED
    if (
        type(enabled) is not bool
        or not isinstance(revision, str)
        or not revision.strip()
        or len(revision) > 64
    ):
        raise ValueError("Capture requires an explicit valid operational configuration")
    return dict(
        taxonomy_version=TAXONOMY_VERSION,
        revision=revision,
        configuration_digest=capture_digest(),
        enabled=enabled,
        published_retention_days=published,
        unpublished_retention_days=unpublished,
    )


def matches_runtime(interval):
    from .knowledge_gap_domains import capture_evidence_compatible

    try:
        return capture_evidence_compatible() and all(
            getattr(interval, key) == value
            for key, value in runtime_configuration().items()
        )
    except (ValueError, TypeError, AttributeError, OSError):
        return False


@transaction.atomic
def record_transition(*, workers_quiesced=False, certify_previous=False):
    """Server operator attests a drained deployment; never accept a supplied date.

    Certification is an operational attestation, not automatic fleet discovery.
    If stability of the previous deployment is unknown, leave it uncertified.
    """
    if workers_quiesced is not True:
        raise ValueError("Drain workers before recording an operational transition")
    configuration = runtime_configuration()
    coverage_lock()
    now = timezone.now().astimezone(UTC)
    previous = KnowledgeGapCaptureInterval.objects.order_by("-started_at").first()
    if previous is not None:
        if (
            previous.ended_at is not None
            or now <= previous.started_at
            or (
                previous.retention_checked_at is not None
                and now < previous.retention_checked_at
            )
        ):
            raise ValueError("Cannot backdate, reopen, or overlap operational history")
        previous.ended_at = now
        previous.certified = certify_previous is True
        previous.save(update_fields=["ended_at", "certified"])
    elif certify_previous:
        raise ValueError("There is no previous interval to certify")
    return KnowledgeGapCaptureInterval.objects.create(
        started_at=now, retention_checked_at=now, **configuration
    )


def current_interval(*, now):
    row = (
        KnowledgeGapCaptureInterval.objects.filter(started_at__lte=now)
        .filter(Q(ended_at__isnull=True) | Q(ended_at__gt=now))
        .first()
    )
    return row if row is not None and matches_runtime(row) else None


def capture_configured(*, event_at, now):
    current = current_interval(now=now)
    if current is None or not current.enabled:
        return False
    # No backfill from historical Messages: admit only events from the currently
    # configured deployment interval. Delayed/mismatched turns add no category.
    if event_at > now:
        return False
    event = (
        KnowledgeGapCaptureInterval.objects.filter(started_at__lte=event_at)
        .filter(Q(ended_at__isnull=True) | Q(ended_at__gt=event_at))
        .first()
    )
    return (
        event is not None
        and event.enabled
        and event.taxonomy_version == current.taxonomy_version
        and event.revision == current.revision
        and bool(event.configuration_digest)
        and event.configuration_digest == current.configuration_digest
    )


def month_bounds(month):
    start = datetime(month.year, month.month, 1, tzinfo=UTC)
    end = datetime(
        month.year + (month.month == 12), month.month % 12 + 1, 1, tzinfo=UTC
    )
    return start, end


def policy_history(*, month, now):
    """Minimum independently RECORDED policy since month start, or legacy None.

    This history is global and includes disabled/uncertified intervals: they can
    shorten retention, but cannot authorize disclosure. Never infer it from data.
    """
    start, _ = month_bounds(month)
    rows = list(
        KnowledgeGapCaptureInterval.objects.filter(started_at__lte=now).order_by(
            "started_at"
        )
    )
    cursor, selected = start, []
    for row in rows:
        end = row.ended_at or now
        if end <= start or row.started_at > now:
            continue
        if row.started_at > cursor:
            return None
        selected.append(row)
        cursor = max(cursor, end)
    if not selected or cursor < now:
        return None
    return (
        min(row.published_retention_days for row in selected),
        min(row.unpublished_retention_days for row in selected),
    )


def month_covered(*, month, now, end=None):
    current = current_interval(now=now)
    if current is None:
        return False
    start, month_end = month_bounds(month)
    end = month_end if end is None else end
    if end < month_end or end > now:
        return False
    # Unknown deployments AFTER the reporting month can also have affected its
    # retention/source integrity. Do not restore eligibility after such a period.
    if KnowledgeGapCaptureInterval.objects.filter(
        ended_at__gt=start, ended_at__lte=now, certified=False
    ).exists():
        return False
    cursor = start
    for row in KnowledgeGapCaptureInterval.objects.filter(
        started_at__lt=end,
    ).order_by("started_at"):
        until = row.ended_at
        if until is not None and until <= start:
            continue
        if (
            row.started_at > cursor
            or until is None
            or not row.certified
            or not row.enabled
            or row.taxonomy_version != TAXONOMY_VERSION
            or not row.configuration_digest
            or row.configuration_digest
            != current_interval(now=now).configuration_digest
        ):
            return False
        cursor = max(cursor, until)
        if cursor >= end:
            return policy_history(month=month, now=now) is not None
    return False


def deadline_from_policy(
    *, institution_id, month, days, published_at=None, cohort_month=None
):
    from apps.institutions.models import (
        AnalyticsCohortRelease,
        AnalyticsMonthlyPublication,
    )

    published, unpublished = days
    _, closed = month_bounds(month)
    deadline = closed + timedelta(days=unpublished)
    first = AnalyticsMonthlyPublication.objects.filter(
        institution_id=institution_id, month=month
    ).aggregate(first=Min("published_at"))["first"]
    # T v2 consumes marks by EVENT month; a cohort can cross month boundaries.
    # Only immutable public release metadata is consulted, never marks/failures.
    start, _ = month_bounds(month)
    for release in AnalyticsCohortRelease.objects.filter(
        institution_id=institution_id, family="T", month__lte=month
    ):
        from apps.institutions.cohort_accounting import validate_release

        profile = validate_release(release)
        if cohort_month is not None and release.month != cohort_month:
            continue
        if (
            month_bounds(release.month)[1] + timedelta(days=profile.observation_days)
            > start
        ):
            first = min(first, release.created_at) if first else release.created_at
    for instant in (first, published_at):
        if instant is not None:
            deadline = min(deadline, instant + timedelta(days=published))
    return deadline


def public_deadline(
    *, institution_id, month, now, published_at=None, cohort_month=None
):
    days = policy_history(month=month, now=now)
    if days is None:
        return None
    return deadline_from_policy(
        institution_id=institution_id,
        month=month,
        days=days,
        published_at=published_at,
        cohort_month=cohort_month,
    )


def effective_time(now):
    checked = KnowledgeGapCaptureInterval.objects.aggregate(
        checked=Max("retention_checked_at")
    )["checked"]
    return max(now, checked) if checked is not None else now


def observe_operational_time(now):
    """Only report/cleanup operations call this, unconditionally on private data.

    Must hold coverage_lock in an atomic transaction. Private capture never
    advances this clock. Closed intervals retain their immutable evidence.
    """
    row = KnowledgeGapCaptureInterval.objects.filter(ended_at__isnull=True).first()
    if (
        row is not None
        and now >= row.started_at
        and (row.retention_checked_at is None or now > row.retention_checked_at)
    ):
        row.retention_checked_at = now
        row.save(update_fields=["retention_checked_at"])
    return effective_time(now)
