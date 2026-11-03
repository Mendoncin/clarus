"""Server-only capture authorization and UTC retention deadlines (proposed D8).

No question content, category counts or publication permissions are involved.
The unpublished deadline is a hard cap even if a late publication exists.
"""

from datetime import UTC, datetime, timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Min

from apps.institutions.models import AnalyticsMonthlyPublication, Institution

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
def mark_deadline(*, institution_id, month, published_at=None):
    """Establish/tighten a durable deadline; it can NEVER move forward.

    The parent lock is also held by capture, publication and cleanup. No FK to
    a snapshot or taxonomy: deleting/versioning either cannot erase this limit.
    Calling this function is a write; --check-retention only uses retention_days.
    """
    Institution.objects.select_for_update().only("pk").get(pk=institution_id)
    published_days, unpublished_days = retention_days()
    closed_at = datetime(
        month.year + (month.month == 12), month.month % 12 + 1, 1, tzinfo=UTC
    )
    deadline = closed_at + timedelta(days=unpublished_days)
    # Any publication may only SHORTEN retention. Across definition versions,
    # the earliest publication is the most restrictive. Never inspect its payload.
    first_publication = AnalyticsMonthlyPublication.objects.filter(
        institution_id=institution_id, month=month
    ).aggregate(first=Min("published_at"))["first"]
    for instant in (first_publication, published_at):
        if instant is not None:
            deadline = min(deadline, instant + timedelta(days=published_days))
    scope, _ = KnowledgeGapRetentionScope.objects.get_or_create(
        institution_id=institution_id, month=month, defaults={"deadline": deadline}
    )
    if deadline < scope.deadline:
        scope.deadline = deadline
        scope.save(update_fields=["deadline"])
    return scope.deadline
