"""F04 internal writer and read-only post-processing. Production gates closed."""

import logging
import os
from datetime import UTC, date, timedelta

from django.conf import settings
from django.db import connection, transaction
from django.utils import timezone

from apps.conversations.knowledge_gap_domains import TAXONOMY_VERSION

from . import cohort_accounting as accounting
from . import cohort_privacy as mechanism
from . import disclosure
from .cohort_contributions import cohort_inputs
from .models import AnalyticsCohortRelease, AnalyticsCohortSnapshot, Institution
from .monthly import bounds, first_month, institution_month_eligible, next_month

DEFINITIONS_VERSION = 5  # D-N1(a): canonical; v4 is historical read-only.
COHORT_RELEASE_APPROVED = False
THEMATIC_COHORT_COVERAGE_APPROVED = False
logger = logging.getLogger(__name__)


def configured_profile():
    profile = mechanism.profile_from_dict(settings.CLARUS_ANALYTICS_COHORT_PROFILE)
    if (
        profile.observation_days != 7
        or profile.observation_days != settings.CLARUS_ANALYTICS_COHORT_OBSERVATION_DAYS
    ):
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
            "question_intensity": mechanism.intensity_proportions(
                cells, profile.q("H")
            ),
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
    if not authorized(family):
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
        domains = ()
        if family == "T":
            domains = thematic_context(
                institution_id=institution_id,
                month=month,
                now=max(now, timezone.now()),
                profile=profile,
            )
            if not domains:
                return None
        from .ledger_integrity import (
            complete_publication,
            require_publication_integrity,
        )

        attempt = require_publication_integrity(
            institution_id=institution_id,
            month=month,
            family=family,
            kind="cohort",
            profile=profile,
        )
        inputs = cohort_inputs(
            institution_id=institution_id,
            month=month,
            observation_days=profile.observation_days,
            domains=domains,
        )
        cells = mechanism.protect_vector(inputs[family], family=family, profile=profile)
        payload = family_payload(family, cells, profile)
        if not authorized(family) or configured_profile().digest != profile.digest:
            transaction.set_rollback(True)
            return None
        if family == "T":
            # Every possible event-month scope, including empty scopes.
            from apps.conversations.knowledge_gap_retention import mark_deadline

            published_at = max(now, timezone.now())
            for event_month in capture_months(month, profile):
                mark_deadline(
                    institution_id=institution_id,
                    month=event_month,
                    cohort_month=month,
                    published_at=published_at,
                    now=published_at,
                )
            if domains != thematic_context(
                institution_id=institution_id,
                month=month,
                now=max(published_at, timezone.now()),
                profile=profile,
                published_at=published_at,
            ):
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
        snapshot = AnalyticsCohortSnapshot.objects.create(
            release=release, definitions_version=DEFINITIONS_VERSION, payload=payload
        )
        complete_publication(attempt=attempt, release=release)
        return snapshot


def read_family(*, institution_id, month, family):
    release = AnalyticsCohortRelease.objects.filter(
        institution_id=institution_id, month=month, family=family
    ).first()
    if release is None:
        return None
    profile = accounting.validate_release(release)
    if profile.observation_days != 7:
        return None  # Historical evidence remains intact; v5 now states W=7.
    snapshot = AnalyticsCohortSnapshot.objects.filter(release=release).first()
    if snapshot is None or snapshot.definitions_version != DEFINITIONS_VERSION:
        return None
    if family == "T" and not thematic_snapshot_compatible(
        institution_id=institution_id, month=month, now=timezone.now(), profile=profile
    ):
        return None
    # Verify the public snapshot from immutable protected evidence; no raw queries.
    from .cohort_legacy import legacy_payload

    current = family_payload(family, release.protected_cells, profile)
    if snapshot.payload != current and (
        family not in {"H", "F"}
        or snapshot.payload != legacy_payload(family, release.protected_cells, profile)
    ):
        raise ValueError("Inconsistent cohort snapshot")
    return release, snapshot


def quarter_months(start):
    if start.day != 1 or start.month not in {1, 4, 7, 10}:
        raise ValueError("Canonical calendar quarter required")
    second = next_month(start)
    return start, second, next_month(second)


def missing_state(*, institution_id, month, family):
    """Only immutable release/public institution metadata decides permanence."""
    institution = Institution.objects.get(pk=institution_id)
    if (
        not institution_month_eligible(institution, month)
        or month.isoformat() < configured_profile().effective_from
        or accounting.has_incompatible_v1_history(institution_id=institution_id)
        or AnalyticsCohortRelease.objects.filter(
            institution_id=institution_id, month=month, family=family
        ).exists()
    ):
        return "withheld_by_policy"
    if family == "T":
        return thematic_period_state(
            institution_id=institution_id, month=month, now=timezone.now()
        )
    return "not_published"


def quarterly_payload(*, institution_id, start, family):
    if family not in {"F", "T"}:
        raise ValueError("Quarterly family must be F or T")
    if not authorized(family):
        return {"state": "withheld_by_policy"}
    families = ("H", "F") if family == "F" else ("T",)
    inputs, missing = {}, []
    for f in families:
        inputs[f] = []
        for month in quarter_months(start):
            item = read_family(institution_id=institution_id, month=month, family=f)
            if item is None:
                missing.append(
                    missing_state(institution_id=institution_id, month=month, family=f)
                )
            else:
                inputs[f].append(item[0])
    if missing:
        return {
            "state": "withheld_by_policy"
            if "withheld_by_policy" in missing
            else "not_published"
        }
    releases = [r for rows in inputs.values() for r in rows]
    if len({r.profile_digest for r in releases}) != 1:
        return {"state": "withheld_by_policy"}
    profile = accounting.validate_release(releases[0])
    if family == "F":
        protected_h = sum(sum(r.protected_cells) for r in inputs["H"])
        if protected_h < mechanism.fallback_gate(profile.q("F")):
            return {"state": "insufficient_protected_evidence"}
    cells = [
        sum(r.protected_cells[i] for r in inputs[family])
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
            h = (
                family_payload(
                    "H", item[0].protected_cells, accounting.validate_release(item[0])
                )
                if item
                else {
                    k: {
                        "state": missing_state(
                            institution_id=institution_id, month=month, family="H"
                        )
                    }
                    for k in h
                }
            )
    quarter = month.replace(month=(month.month - 1) // 3 * 3 + 1)
    fallback = quarterly_payload(
        institution_id=institution_id, start=quarter, family="F"
    )
    if (
        fallback["state"] != "withheld_by_policy"
        and authorized("F")
        and not eligible(
            quarter_months(quarter)[-1], now=now, profile=configured_profile()
        )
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


def capture_months(month, profile):
    """Public superset of all event months for [cohort start, month end+W)."""
    end = bounds(month)[1] + timedelta(days=profile.observation_days)
    result = []
    while bounds(month)[0] < end:
        result.append(month)
        month = next_month(month)
    return tuple(result)


def thematic_context(*, institution_id, month, now, profile, published_at=None):
    """Public operational evidence only, never mark/failure/event existence.

    Caller holds Institution lock; capture/cleanup share the global lock.
    Domains and one operational revision must cover the ENTIRE capture window.
    Expired source availability follows public policy/release times, never the
    private diagnostic/mark tables. coverage=partial does not certify classifier
    accuracy or that every turn produced a classification.
    """
    from apps.conversations.knowledge_gap_coverage import (
        coverage_lock,
        current_interval,
        month_covered,
        observe_operational_time,
        public_deadline,
    )
    from apps.conversations.knowledge_gap_domains import publishable_policies
    from apps.conversations.models import (
        KnowledgeGapCaptureEpoch,
        KnowledgeGapCaptureInterval,
    )

    if not authorized("T"):
        return ()
    from apps.conversations.knowledge_gap_retention import (
        prepared_deadline,
        validate_cohort_retention,
    )

    validate_cohort_retention(for_publication=True)
    coverage_lock()
    now = observe_operational_time(now)
    start, closed = bounds(month)
    end = closed + timedelta(days=profile.observation_days)
    current = current_interval(now=now)
    if current is None or not month_covered(month=month, now=now, end=end):
        return ()
    rows = KnowledgeGapCaptureInterval.objects.filter(
        started_at__lt=end, ended_at__gt=start
    )
    if any(row.revision != current.revision for row in rows):
        return ()
    epoch = KnowledgeGapCaptureEpoch.objects.filter(
        taxonomy_version=TAXONOMY_VERSION
    ).first()
    if (
        epoch is None
        or epoch.started_at > start
        or epoch.retention_owned_from is None
        or epoch.retention_owned_from > start
        or epoch.retention_integrity_from is None
        or epoch.retention_integrity_from > start
    ):
        return ()
    domains = publishable_policies(institution_id, start=start)
    if not domains:
        return ()
    for event_month in capture_months(month, profile):
        prepared = prepared_deadline(
            institution_id=institution_id, cohort_month=month, event_month=event_month
        )
        if prepared is None or now >= prepared:
            logger.warning(
                "Thematic publication blocked: prospective retention preparation is absent or expired. "
                "Prepare both event-month scopes before cohort start; do not extend historical deadlines."
            )
            return ()
        deadline = public_deadline(
            institution_id=institution_id,
            month=event_month,
            now=now,
            cohort_month=month,
            published_at=now if published_at is None else published_at,
        )
        if deadline is None or now >= deadline:
            return ()
    return domains


def thematic_period_state(*, institution_id, month, now):
    """Read-only public calendar/configuration decision; no private scopes/marks."""
    from apps.conversations.knowledge_gap_coverage import (
        current_interval,
        month_covered,
        public_deadline,
    )
    from apps.conversations.knowledge_gap_domains import publishable_policies
    from apps.conversations.knowledge_gap_retention import (
        prepared_deadline,
        validate_cohort_retention,
    )
    from apps.conversations.models import KnowledgeGapCaptureEpoch

    try:
        profile = configured_profile()
        validate_cohort_retention(for_publication=True)
        start, closed = bounds(month)
        epoch = KnowledgeGapCaptureEpoch.objects.filter(
            taxonomy_version=TAXONOMY_VERSION
        ).first()
        if (
            epoch is None
            or epoch.started_at > start
            or epoch.retention_owned_from is None
            or epoch.retention_owned_from > start
            or epoch.retention_integrity_from is None
            or epoch.retention_integrity_from > start
            or current_interval(now=now) is None
            or not publishable_policies(institution_id, start=start)
        ):
            return "withheld_by_policy"
        # After cohort start, absent preparation is irreversible. These scopes
        # are operator metadata, including institutions with zero private data.
        if now >= start and any(
            (
                deadline := prepared_deadline(
                    institution_id=institution_id,
                    cohort_month=month,
                    event_month=event_month,
                )
            )
            is None
            or now >= deadline
            for event_month in capture_months(month, profile)
        ):
            return "withheld_by_policy"
        if not eligible(month, now=now, profile=profile):
            return "not_consolidated"
        if not month_covered(month=month, now=now, end=closed + timedelta(days=7)):
            return "withheld_by_policy"
        for event_month in capture_months(month, profile):
            prepared = prepared_deadline(
                institution_id=institution_id,
                cohort_month=month,
                event_month=event_month,
            )
            if prepared is None or now >= prepared:
                return "withheld_by_policy"
            deadline = public_deadline(
                institution_id=institution_id,
                month=event_month,
                cohort_month=month,
                now=now,
                published_at=now,
            )
            if deadline is None or now >= deadline:
                return "withheld_by_policy"
        return "not_published"
    except (ValueError, TypeError, KeyError):
        return "withheld_by_policy"


def thematic_snapshot_compatible(*, institution_id, month, now, profile):
    """Uniform semantic compatibility of protected T, independent of source expiry."""
    from apps.conversations.knowledge_gap_coverage import (
        current_interval,
        month_covered,
    )
    from apps.conversations.knowledge_gap_domains import publishable_policies
    from apps.conversations.models import (
        KnowledgeGapCaptureEpoch,
        KnowledgeGapCaptureInterval,
    )

    start, closed = bounds(month)
    epoch = KnowledgeGapCaptureEpoch.objects.filter(
        taxonomy_version=TAXONOMY_VERSION
    ).first()
    current = current_interval(now=now)
    if (
        epoch is None
        or epoch.retention_owned_from is None
        or epoch.retention_owned_from > start
        or epoch.retention_integrity_from is None
        or epoch.retention_integrity_from > start
        or epoch.started_at > start
        or current is None
        or not publishable_policies(institution_id, start=start)
        or not month_covered(
            month=month, now=now, end=closed + timedelta(days=profile.observation_days)
        )
    ):
        return False
    return (
        not KnowledgeGapCaptureInterval.objects.filter(
            started_at__lt=closed + timedelta(days=profile.observation_days),
            ended_at__gt=start,
        )
        .exclude(revision=current.revision)
        .exists()
    )
