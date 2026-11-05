"""F04 internal writer and read-only post-processing. Production gates closed."""

import os
from datetime import UTC, date, timedelta

from django.conf import settings
from django.db import connection, transaction

from apps.conversations.knowledge_gap_domains import TAXONOMY_VERSION

from . import cohort_accounting as accounting
from . import cohort_privacy as mechanism
from . import disclosure
from .cohort_contributions import cohort_inputs
from .models import AnalyticsCohortRelease, AnalyticsCohortSnapshot, Institution
from .monthly import bounds, first_month, institution_month_eligible, next_month

DEFINITIONS_VERSION = 5  # Separate opt-in schema; v4 remains compatible.
COHORT_RELEASE_APPROVED = False
THEMATIC_COHORT_COVERAGE_APPROVED = False


def configured_profile():
    profile = mechanism.profile_from_dict(settings.CLARUS_ANALYTICS_COHORT_PROFILE)
    if profile.observation_days != settings.CLARUS_ANALYTICS_COHORT_OBSERVATION_DAYS:
        raise ValueError("Capture/release observation-window mismatch")
    return profile


def authorized(family):
    if (
        family not in mechanism.FAMILIES
        or settings.CLARUS_ANALYTICS_COHORT_ENABLED is not True
    ):
        return False
    # No test bypass for N2 or new operational coverage requirements.
    if family == "T" and not (
        THEMATIC_COHORT_COVERAGE_APPROVED
        and disclosure.THEMES_CLASSIFIER_INDEPENDENTLY_VALIDATED
        and disclosure.THEMES_PRODUCT_PRIVACY_APPROVED
        and disclosure.THEMES_RELEASE_APPROVED
        and settings.CLARUS_ANALYTICS_THEMES_ENABLED is True
    ):
        return False
    if family in {"H", "F"} and settings.CLARUS_ANALYTICS_ACTIVITY_ENABLED is not True:
        return False
    isolated = (
        os.environ.get("DJANGO_SETTINGS_MODULE") == "config.settings.test"
        and settings.CLARUS_ANALYTICS_ISOLATED_TEST_MODE is True
        and connection.settings_dict["NAME"].startswith("test_")
    )
    existing_approval = (
        disclosure.ACTIVITY_RELEASE_APPROVED
        if family in {"H", "F"}
        else disclosure.THEMES_RELEASE_APPROVED
    )
    if not (COHORT_RELEASE_APPROVED and existing_approval) and not isolated:
        return False
    try:
        configured_profile()
    except (ValueError, TypeError, KeyError):
        return False
    return True


def eligible(month, *, now, profile):
    # Strictly more than max W, fixed by calendar; no private activity branch.
    return now.astimezone(UTC) >= bounds(month)[1] + timedelta(
        days=profile.observation_days + 1
    )


def family_payload(family, cells, profile, *, months=1):
    if family == "H":
        return {
            "conversations_started": mechanism.volume_interval(cells, profile.q("H")),
            "question_intensity": mechanism.intensity_proportions(cells),
        }
    if family == "F":
        return mechanism.fallback_interval(cells, profile.q("F"), months=months)
    if family == "T":
        # Statistical post-processing is independently testable. This is NOT
        # authorization to publish: the writer and API keep T closed.
        categories = mechanism.recurring_themes(cells, profile.q("T"), months=months)
        return {
            "state": "classified" if categories else "insufficient_protected_evidence",
            "taxonomy_version": TAXONOMY_VERSION,
            "coverage": "partial",
            "themes": categories,
        }
    raise ValueError("Unsupported family")


def publish_family(*, institution_id, month, family, now):
    if type(month) is not date or month.day != 1 or family not in mechanism.FAMILIES:
        raise ValueError("Canonical family/month required")
    if not authorized(family) or family == "T":
        return None
    profile = configured_profile()
    if month < first_month() or not eligible(month, now=now, profile=profile):
        return None
    with transaction.atomic():
        institution = Institution.objects.select_for_update().get(pk=institution_id)
        if (
            not institution.is_active
            or not authorized(family)
            or configured_profile().digest != profile.digest
        ):
            return None
        existing = AnalyticsCohortRelease.objects.filter(
            institution=institution, family=family, month=month
        ).first()
        if existing:
            accounting.validate_release(existing)
            # No recharge or redraw even after snapshot deletion or profile change.
            return AnalyticsCohortSnapshot.objects.filter(release=existing).first()
        if not institution_month_eligible(
            institution, month
        ) or not accounting.eligibility(
            institution_id=institution_id, month=month, family=family, profile=profile
        ):
            return None
        inputs = cohort_inputs(
            institution_id=institution_id,
            month=month,
            observation_days=profile.observation_days,
        )
        cells = mechanism.protect_vector(inputs[family], family=family, profile=profile)
        payload = family_payload(family, cells, profile)
        if not authorized(family) or configured_profile().digest != profile.digest:
            transaction.set_rollback(True)
            return None
        release = AnalyticsCohortRelease.objects.create(
            institution=institution,
            family=family,
            month=month,
            cohort_start=month,
            cohort_end=month,
            partition=mechanism.PARTITION,
            mechanism=mechanism.MECHANISM,
            profile_version=profile.version,
            profile_digest=profile.digest,
            profile=profile.as_dict(),
            charge_ratio=str(profile.cost(family)),
            protected_cells=cells,
        )
        return AnalyticsCohortSnapshot.objects.create(
            release=release, definitions_version=DEFINITIONS_VERSION, payload=payload
        )


def read_family(*, institution_id, month, family):
    release = AnalyticsCohortRelease.objects.filter(
        institution_id=institution_id, month=month, family=family
    ).first()
    if release is None:
        return None
    accounting.validate_release(release)
    snapshot = AnalyticsCohortSnapshot.objects.filter(release=release).first()
    if snapshot is None or snapshot.definitions_version != DEFINITIONS_VERSION:
        return None
    # Verify the public snapshot from immutable protected evidence; no raw queries.
    profile = mechanism.profile_from_dict(release.profile)
    if snapshot.payload != family_payload(family, release.protected_cells, profile):
        raise ValueError("Inconsistent cohort snapshot")
    return release, snapshot


def quarter_months(start):
    if start.day != 1 or start.month not in {1, 4, 7, 10}:
        raise ValueError("Canonical calendar quarter required")
    second = next_month(start)
    return start, second, next_month(second)


def quarterly_payload(*, institution_id, start, family):
    unavailable = {"state": "not_published"}
    if family not in {"F", "T"}:
        raise ValueError("Quarterly family must be F or T")
    if not authorized(family):
        return {"state": "withheld_by_policy"}
    inputs = [
        read_family(institution_id=institution_id, month=m, family=family)
        for m in quarter_months(start)
    ]
    if any(item is None for item in inputs):
        return unavailable  # Missing is never a true zero.
    releases = [item[0] for item in inputs]
    if len({r.profile_digest for r in releases}) != 1:
        return {"state": "withheld_by_policy"}
    profile = accounting.validate_release(releases[0])
    cells = [
        sum(r.protected_cells[i] for r in releases)
        for i in range(mechanism.FAMILIES[family])
    ]
    return family_payload(family, cells, profile, months=3)


def report(*, institution_id, month, now):
    withheld = {"state": "withheld_by_policy"}
    h = {
        "conversations_started": withheld.copy(),
        "question_intensity": withheld.copy(),
    }
    if authorized("H"):
        profile = configured_profile()
        if not eligible(month, now=now, profile=profile):
            h = {k: {"state": "not_consolidated"} for k in h}
        else:
            item = read_family(institution_id=institution_id, month=month, family="H")
            h = item[1].payload if item else {k: {"state": "not_published"} for k in h}
    quarter = month.replace(month=(month.month - 1) // 3 * 3 + 1)
    fallback = quarterly_payload(
        institution_id=institution_id, start=quarter, family="F"
    )
    if authorized("F") and not eligible(
        quarter_months(quarter)[-1], now=now, profile=configured_profile()
    ):
        fallback = {"state": "not_consolidated"}
    return {
        "definitions_version": DEFINITIONS_VERSION,
        "cohort_month": month.strftime("%Y-%m"),
        "quarter": f"{quarter.year}-Q{(quarter.month - 1) // 3 + 1}",
        "utilization": h,
        "conversation_fallback": fallback,
        "knowledge_gaps": {
            "state": "withheld_by_policy",
            "taxonomy_version": TAXONOMY_VERSION,
            "coverage": "partial",
            "themes": [],
        },
    }
