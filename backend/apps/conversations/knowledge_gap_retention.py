"""Server-only capture authorization and UTC retention deadlines (proposed D8).

No question content, category counts or publication permissions are involved.
The unpublished deadline is a hard cap even if a late publication exists.
"""

from datetime import UTC

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.institutions.models import Institution

from .models import KnowledgeGapRetentionScope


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
def mark_deadline(*, institution_id, month, published_at=None, now=None):
    """Establish/tighten a durable deadline; it can NEVER move forward.

    The parent lock is also held by capture, publication and cleanup. No FK to
    a snapshot or taxonomy: deleting/versioning either cannot erase this limit.
    Calling this function is a write; --check-retention only uses retention_days.
    """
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
        institution_id=institution_id, month=month, days=days, published_at=published_at
    )
    scope, _ = KnowledgeGapRetentionScope.objects.get_or_create(
        institution_id=institution_id, month=month, defaults={"deadline": deadline}
    )
    if deadline < scope.deadline:
        scope.deadline = deadline
        scope.save(update_fields=["deadline"])
    return scope.deadline
