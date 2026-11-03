"""Server-only capture authorization and UTC retention deadlines (proposed D8).

No question content, category counts or publication permissions are involved.
The unpublished deadline is a hard cap even if a late publication exists.
"""

from datetime import UTC, datetime, timedelta

from django.conf import settings
from django.db.models import Min

from apps.institutions.models import AnalyticsMonthlyPublication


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


def mark_deadline(*, institution_id, month):
    published_days, unpublished_days = retention_days()
    closed_at = datetime(
        month.year + (month.month == 12), month.month % 12 + 1, 1, tzinfo=UTC
    )
    deadline = closed_at + timedelta(days=unpublished_days)
    # Any publication may only SHORTEN retention. Across definition versions,
    # the earliest publication is the most restrictive. Never inspect its payload.
    published_at = AnalyticsMonthlyPublication.objects.filter(
        institution_id=institution_id, month=month
    ).aggregate(first=Min("published_at"))["first"]
    if published_at is not None:
        deadline = min(deadline, published_at + timedelta(days=published_days))
    return deadline
