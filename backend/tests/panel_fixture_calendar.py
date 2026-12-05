"""UTC fixture calendar; no global clock override or product configuration."""

from datetime import UTC, date, datetime, timedelta


def eligible_feedback_month(now, *, first_month):
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError("Fixture calendar requires an aware UTC instant")
    now = now.astimezone(UTC)
    boundary = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    # The previous month becomes eligible exactly seven days after closing.
    if now < boundary + timedelta(days=7):
        boundary = (boundary - timedelta(days=1)).replace(day=1)
    month = (boundary - timedelta(days=1)).date().replace(day=1)
    if month < date.fromisoformat(first_month + "-01"):
        raise ValueError("No eligible supported month for the Panel fixture")
    return month
