"""Cohort-aware exact accounting; caller holds the Institution row lock.

V1 coverage is conservatively universal because no historical attribution was
recorded. Unknown cost is a blocker, never a free release. Independent v2 draws
for a tenant with incompatible v1 publications are blocked pending an audit.
"""

from fractions import Fraction

from .cohort_privacy import FAMILIES, MECHANISM, PARTITION, profile_from_dict
from .models import (
    AnalyticsCohortRelease,
    AnalyticsMonthlyPublication,
    AnalyticsPrivacyRelease,
)
from .privacy_accounting import validate_release as validate_v1


def validate_release(release):
    profile = profile_from_dict(release.profile, historical=True)
    if (
        release.family not in FAMILIES
        or release.month.day != 1
        or release.cohort_start != release.month
        or release.cohort_end != release.month
        or release.partition != PARTITION
        or release.mechanism != MECHANISM
        or release.profile_version != profile.version
        or release.profile_digest != profile.digest
        or Fraction(release.charge_ratio) != profile.cost(release.family)
        or release.month.isoformat() < profile.effective_from
        or len(release.protected_cells) != FAMILIES[release.family]
        or any(type(x) is not int for x in release.protected_cells)
    ):
        raise ValueError("Invalid cohort accounting evidence")
    return profile


def composed_cost(cohort, releases, legacy=()):
    """exp(B(m)); parallel maximum is taken AFTER per-cohort multiplication."""
    cost = Fraction(1)
    for release in legacy:
        validate_v1(release)
        if release.legacy:
            raise ValueError("Unknown legacy cost")
        cost *= Fraction(release.charge_ratio)  # Universal conservative cover(v1).
    for release in releases:
        validate_release(release)
        if release.cohort_start <= cohort <= release.cohort_end:
            cost *= Fraction(release.charge_ratio)
    return cost


def has_incompatible_v1_history(*, institution_id):
    """V1 has no cohort attribution: its history blocks all new v2 draws.

    Read-only metadata predicate shared by writer eligibility and missing-state
    reporting. Existing compatible v2 publications remain readable.
    """
    return (
        AnalyticsPrivacyRelease.objects.filter(institution_id=institution_id).exists()
        or AnalyticsMonthlyPublication.objects.filter(
            institution_id=institution_id
        ).exists()
    )


def eligibility(*, institution_id, month, family, profile):
    if (
        family not in FAMILIES
        or month.day != 1
        or month.isoformat() < profile.effective_from
    ):
        return False
    if has_incompatible_v1_history(institution_id=institution_id):
        return False  # Historical coverage cannot certify compatible independent draws.
    # Legacy incompatibility is sufficient to deny, before parsing unknown costs.
    # composed_cost itself still rejects unknown cost in explicit audits.
    history = list(AnalyticsCohortRelease.objects.filter(institution_id=institution_id))
    composed = composed_cost(month, history)
    ceiling = profile.ceiling
    for release in history:
        old = validate_release(release)
        if release.month == month:
            if release.family == family or old.digest != profile.digest:
                return False
            ceiling = min(ceiling, old.ceiling)
        if (
            old.digest != profile.digest
            and release.month.isoformat() >= profile.effective_from
        ):
            return (
                False  # A changed profile can only start in compatible future months.
            )
    return composed * profile.cost(family) <= ceiling
