"""Durable one-draw-per-month reservation and exact sequential accounting.

Caller MUST hold the Institution row lock in the snapshot transaction. A profile
change cannot reset budgets; this implementation freezes the first profile and
requires an explicit reviewed migration for future parameter transitions.
"""

from fractions import Fraction

from .models import AnalyticsCohortRelease, AnalyticsPrivacyRelease
from .privacy import privacy_profile, profile_from_dict


def validate_release(release):
    """Verify persisted accounting, never manufacture or repair missing evidence."""
    if release is None or release.month.day != 1:
        raise ValueError("Missing or invalid Analytics accounting")
    if release.legacy:
        if (
            release.charge_ratio != "unknown"
            or release.profile
            or release.profile_digest
        ):
            raise ValueError("Invalid legacy Analytics accounting")
        return
    profile = profile_from_dict(release.profile)
    try:
        charge = Fraction(release.charge_ratio)
    except (ValueError, TypeError, ZeroDivisionError):
        raise ValueError("Invalid Analytics privacy charge") from None
    if release.profile_digest != profile.fingerprint or charge != profile.release_ratio:
        raise ValueError("Invalid Analytics privacy charge")


def reserve_release(*, institution_id, month):
    # Incompatible v1 draws cannot overlap an existing v2 cohort history.
    if AnalyticsCohortRelease.objects.filter(institution_id=institution_id).exists():
        return None
    profile = privacy_profile()
    releases = AnalyticsPrivacyRelease.objects.filter(institution_id=institution_id)
    if releases.filter(month=month).exists():
        return None
    composed = profile.release_ratio
    for release in releases.filter(legacy=False):
        validate_release(release)
        if release.profile_digest != profile.fingerprint:
            return None
        # Persisted ratios are public privacy charges, never private counts/noise.
        composed *= Fraction(release.charge_ratio)
    if composed > profile.cumulative_limit:
        return None
    return AnalyticsPrivacyRelease.objects.create(
        institution_id=institution_id,
        month=month,
        legacy=False,
        profile_digest=profile.fingerprint,
        profile=profile.as_dict(),
        charge_ratio=str(profile.release_ratio),
    )
