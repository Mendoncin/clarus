"""Durable one-draw-per-month reservation and exact sequential accounting.

Caller MUST hold the Institution row lock in the snapshot transaction. A profile
change cannot reset budgets; this implementation freezes the first profile and
requires an explicit reviewed migration for future parameter transitions.
"""

from fractions import Fraction

from .models import AnalyticsPrivacyRelease
from .privacy import privacy_profile


def reserve_release(*, institution_id, month):
    profile = privacy_profile()
    releases = AnalyticsPrivacyRelease.objects.filter(institution_id=institution_id)
    if releases.filter(month=month).exists():
        return None
    composed = profile.release_ratio
    for release in releases.filter(legacy=False):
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
