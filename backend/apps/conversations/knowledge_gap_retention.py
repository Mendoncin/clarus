"""Server-only capture authorization and UTC retention deadlines (proposed D8).

No question content, category counts or publication permissions are involved.
The unpublished deadline is a hard cap even if a late publication exists.
"""

from datetime import UTC, date

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.institutions.models import Institution

from .models import KnowledgeGapCaptureEpoch, KnowledgeGapRetentionScope


def capture_authorized():
    return settings.CLARUS_KNOWLEDGE_CAPTURE_ENABLED is True


def retention_days():
    published = settings.CLARUS_KNOWLEDGE_RETENTION_DAYS
    unpublished = settings.CLARUS_KNOWLEDGE_UNPUBLISHED_RETENTION_DAYS
    if type(published) is not int or not 0 <= published <= 30:
        raise ValueError("Published retention must be between zero and thirty days")
    if type(unpublished) is not int or not 0 <= unpublished <= 45:
        raise ValueError(
            "Unpublished retention must be between zero and forty-five days"
        )
    return published, unpublished


@transaction.atomic
def mark_deadline(
    *, institution_id, month, published_at=None, now=None, cohort_month=None
):
    """Establish/tighten a durable deadline; it can NEVER move forward.

    The parent lock is also held by capture, publication and cleanup. No FK to
    a snapshot or taxonomy: deleting/versioning either cannot erase this limit.
    Calling this function is a write; --check-retention only uses retention_days.
    """
    if (
        type(month) is not date
        or month.day != 1
        or (
            cohort_month is not None
            and (type(cohort_month) is not date or cohort_month.day != 1)
        )
    ):
        raise ValueError("Canonical event and consuming cohort months required")
    Institution.objects.select_for_update().only("pk").get(pk=institution_id)
    from .knowledge_gap_coverage import (
        coverage_lock,
        deadline_from_policy,
        effective_time,
        policy_history,
    )

    coverage_lock()
    checked_at = timezone.now().astimezone(UTC)
    if now is not None:
        checked_at = max(checked_at, now)
    checked_at = effective_time(checked_at)
    configured = retention_days()  # Also validate legacy settings.
    # For prospective months, the global record is authoritative. Unrecorded
    # setting changes cannot first shorten a private scope and later revive it.
    days = policy_history(month=month, now=checked_at) or configured
    deadline = deadline_from_policy(
        institution_id=institution_id,
        month=month,
        days=days,
        published_at=published_at,
        cohort_month=cohort_month,
    )
    if cohort_month is not None:
        from .knowledge_gap_coverage import month_bounds
        from .knowledge_gap_domains import TAXONOMY_VERSION

        epoch = KnowledgeGapCaptureEpoch.objects.filter(
            taxonomy_version=TAXONOMY_VERSION
        ).first()
        # Established broad historical deadlines are NEVER relaxed or reassigned.
        # Only PRE-ownership consumers can inherit that historical responsibility.
        # Current NULL scopes (e.g. old out-of-window capture) own no later cohort.
        historical = KnowledgeGapRetentionScope.objects.filter(
            institution_id=institution_id, month=month, cohort_month__isnull=True
        ).first()
        if historical is not None and (
            epoch is None
            or epoch.retention_owned_from is None
            or month_bounds(cohort_month)[0] < epoch.retention_owned_from
        ):
            deadline = min(deadline, historical.deadline)
    scope, _ = KnowledgeGapRetentionScope.objects.get_or_create(
        institution_id=institution_id,
        month=month,
        cohort_month=cohort_month,
        defaults={"deadline": deadline},
    )
    if deadline < scope.deadline:
        scope.deadline = deadline
        scope.save(update_fields=["deadline"])
    return scope.deadline


@transaction.atomic
def prepare_cohort_retention(*, institution_id, cohort_month):
    """Internal operator action, before cohort start; never called by capture.

    Materialize ALL possible event scopes, even without private events. Refuse
    retroactive certification of existing unprepared scopes. No deadline moves
    forward. This is operational preparation, not domain/release authorization.
    """
    from .knowledge_gap_coverage import coverage_lock, effective_time, month_bounds
    from .knowledge_gap_domains import TAXONOMY_VERSION

    validate_cohort_retention(for_publication=True)
    if type(cohort_month) is not date or cohort_month.day != 1:
        raise ValueError("Canonical consuming cohort required")
    Institution.objects.select_for_update().only("pk").get(pk=institution_id)
    coverage_lock()
    now = effective_time(timezone.now().astimezone(UTC))
    start, closed = month_bounds(cohort_month)
    epoch = KnowledgeGapCaptureEpoch.objects.filter(
        taxonomy_version=TAXONOMY_VERSION
    ).first()
    if (
        now >= start
        or epoch is None
        or epoch.retention_integrity_from is None
        or start < epoch.retention_integrity_from
    ):
        raise ValueError(
            "Retention must be prepared prospectively after the integrity boundary"
        )
    for event_month in (cohort_month, closed.date()):
        scope = KnowledgeGapRetentionScope.objects.filter(
            institution_id=institution_id, month=event_month, cohort_month=cohort_month
        ).first()
        if scope is not None and scope.prepared_at is None:
            raise ValueError(
                "Cannot retroactively certify an existing unprepared retention scope"
            )
        mark_deadline(
            institution_id=institution_id, month=event_month, cohort_month=cohort_month
        )
        if scope is None:
            KnowledgeGapRetentionScope.objects.filter(
                institution_id=institution_id,
                month=event_month,
                cohort_month=cohort_month,
            ).update(prepared_at=now)


def prepared_deadline(*, institution_id, cohort_month, event_month):
    """Read only independently prepared metadata; never private mark existence."""
    from .knowledge_gap_coverage import month_bounds
    from .knowledge_gap_domains import TAXONOMY_VERSION

    start = month_bounds(cohort_month)[0]
    epoch = KnowledgeGapCaptureEpoch.objects.filter(
        taxonomy_version=TAXONOMY_VERSION
    ).first()
    if (
        epoch is None
        or epoch.retention_integrity_from is None
        or start < epoch.retention_integrity_from
    ):
        return None
    scope = KnowledgeGapRetentionScope.objects.filter(
        institution_id=institution_id,
        month=event_month,
        cohort_month=cohort_month,
        prepared_at__lt=start,
    ).first()
    return scope.deadline if scope else None


def validate_cohort_retention(*, for_publication=False):
    """Trusted calendar-only feasibility: earliest expiry must follow end+W+1."""
    published, unpublished = retention_days()
    if settings.CLARUS_ANALYTICS_COHORT_OBSERVATION_DAYS != 7 or unpublished <= 8:
        raise ValueError(
            "Cohort capture requires W=7 and unpublished retention >=9 days (<=45)"
        )
    if for_publication and published == 0:
        raise ValueError(
            "Zero-day published retention cannot support a new thematic publication"
        )
    return published, unpublished
