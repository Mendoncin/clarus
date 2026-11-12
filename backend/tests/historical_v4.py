"""Frozen pre-F08 algorithms, ONLY for historical property regressions.

Source: bfe9009349ce3dd815c8006e7db37f8e15c08ff7. Never imported by runtime.
The conftest harness binds the snapshot writer to monthly globals for existing
fault injection; the reservation uses this historical namespace for its removed
imports. Existing concurrency/retention assertions retain their meaning.
Runtime writers are removed unconditionally; F08 acceptance never uses this harness.
"""

# ruff: noqa: F403, F405
import os
import sys
from fractions import Fraction

from apps.institutions.models import AnalyticsCohortRelease
from apps.institutions.monthly import *
from apps.institutions.privacy_accounting import validate_release
from django.db import connection

if (
    "pytest" not in sys.modules
    or os.environ.get("DJANGO_SETTINGS_MODULE") != "config.settings.test"
    or not connection.settings_dict["NAME"].startswith("test_")
):
    raise ImportError(
        "Historical v4 algorithms require pytest and a disposable test database"
    )


def publish_month(*, institution_id, month, now):
    """Internal transactional writer, never called by report readers.

    Existing snapshots are never updated. A new definition/configuration cannot
    redraw a spent month. Rollback never refunds an externally consumed intent.
    The operational command owns the outer durable transaction. Other internal
    callers must not expose this result until THEIR outer transaction commits.
    """
    from .analytics import validate_public_payload

    if type(month) is not date or month.day != 1:
        raise ValueError("Analytics month must be a canonical first-of-month date")
    if not (policy.authorized("activity") or policy.authorized("themes")):
        return None
    if legacy_themes_withheld(month) and not policy.authorized("activity"):
        # Retirement alone must not reserve an empty v4 release.
        return None
    if month < first_month() or not eligible(month, now=now):
        return None
    with transaction.atomic():
        institution = Institution.objects.select_for_update().get(pk=institution_id)
        authorizations = (policy.authorized("activity"), policy.authorized("themes"))
        if (
            not any(authorizations)
            or not institution.is_active
            or (legacy_themes_withheld(month) and not authorizations[0])
        ):
            return None
        existing = AnalyticsMonthlyPublication.objects.filter(
            institution_id=institution_id, month=month
        )
        snapshot = existing.filter(
            definitions_version=policy.DEFINITIONS_VERSION
        ).first()
        if snapshot:
            validate_snapshot_accounting(
                snapshot,
                AnalyticsPrivacyRelease.objects.filter(
                    institution_id=institution_id, month=month
                ).first(),
            )
            return (
                snapshot
                if snapshot.policy_version in policy.readable_policy_versions()
                else None
            )
        if not institution_month_eligible(institution, month):
            return None
        if (
            existing.exists()
            or AnalyticsPrivacyRelease.objects.filter(
                institution_id=institution_id, month=month
            ).exists()
        ):
            return None
        from .ledger_integrity import (
            complete_publication,
            require_publication_integrity,
        )

        profile = privacy_profile()
        version = policy.publication_policy_version()
        attempt = require_publication_integrity(
            institution_id=institution_id, month=month, profile=profile
        )
        if attempt is None:
            return None
        release = AnalyticsPrivacyRelease.objects.get(
            institution_id=institution_id, month=month
        )
        mark_deadline(institution_id=institution_id, month=month)
        context = knowledge_context(institution_id=institution_id, month=month, now=now)
        counts = None
        if authorizations[0] or context[0]:
            counts = bounded_inputs(
                institution_id=institution_id,
                month=month,
                profile=profile,
                domains=context[0],
                include_activity=authorizations[0],
            )
        payload = withheld_payload()
        if authorizations[0]:
            scope = {"institution_id": institution_id, "month": month}
            payload["utilization"] = {
                "conversations_started": policy.count_band(
                    counts["conversations"],
                    **scope,
                    metric="conversations",
                    profile=profile,
                ),
                "messages": policy.count_band(
                    counts["total"], **scope, metric="messages", profile=profile
                ),
            }
            payload["fallback"] = policy.fallback_interval(
                counts["fallback"],
                counts["assistant"],
                **scope,
                metric="fallback",
                profile=profile,
            )
        payload["knowledge"] = protected_knowledge(
            institution_id=institution_id,
            month=month,
            now=now,
            inputs=counts,
            context=context,
            profile=profile,
        )
        validate_public_payload(payload)
        # Recheck before snapshot persistence in the internal publisher.
        if (
            (policy.authorized("activity"), policy.authorized("themes"))
            != authorizations
            or privacy_profile().fingerprint != profile.fingerprint
            or policy.publication_policy_version() != version
        ):
            transaction.set_rollback(True)
            return None
        # Establish the first-publication limit in the SAME transaction as its
        # snapshot, including when themes are withheld. Use the start of this
        # insertion as a conservative bound on auto_now_add's published_at.
        published_at = timezone.now()
        mark_deadline(
            institution_id=institution_id, month=month, published_at=published_at
        )
        deadline = public_deadline(
            institution_id=institution_id,
            month=month,
            now=max(now, published_at),
            published_at=published_at,
        )
        if (
            not legacy_themes_withheld(month)
            and (deadline is None or max(now, timezone.now()) >= deadline)
            and policy.authorized("themes")
        ):
            payload["knowledge"] = knowledge_state("not_classified")
        snapshot = AnalyticsMonthlyPublication.objects.create(
            institution_id=institution_id,
            month=month,
            definitions_version=policy.DEFINITIONS_VERSION,
            policy_version=version,
            payload=payload,
        )
        complete_publication(attempt=attempt, release=release)
        return snapshot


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
