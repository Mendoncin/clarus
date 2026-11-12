"""Approved v4 disclosure retirement, separate from v5 capture compatibility.

No verified fleet activation record establishes a safe pre-F05 historical window
in this repository. Migration clocks do not prove worker activation. Consequently
ALL supported UTC months are uncertain and fail closed, including stored releases.
No private data, tenant creation date, runtime default or moving clock defines the
boundary. A future verified cutoff requires an explicitly reviewed policy change
with independent operational evidence; merely deploying again cannot move it.
"""

from datetime import UTC, datetime

# None means UNKNOWN, never "not yet activated". This is a fixed disclosure
# policy, NOT a claimed historical activation timestamp or deployment setting.
VERIFIED_LEGACY_SAFE_BEFORE: datetime | None = None


def legacy_themes_withheld(month):
    cutoff = VERIFIED_LEGACY_SAFE_BEFORE
    if cutoff is None:
        return True
    # [month_start, next_month_start): a transition at the exclusive end does not
    # affect the preceding month; a mid-month transition withholds the whole month.
    end = datetime(
        month.year + (month.month == 12), month.month % 12 + 1, 1, tzinfo=UTC
    )
    return end > cutoff.astimezone(UTC)
