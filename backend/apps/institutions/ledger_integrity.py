"""Publication fencing, read-only audit and deterministic snapshot recovery.

A database cannot attest to its own freshness after a restore. The pinned base
and complete subsequent journal require an independently retained latest position.
An exported candidate is never self-authorizing. Audit/recovery use no private
sources or RNG; only the publication guard may create a v4 budget reservation.
"""

import hashlib
import json
from collections import Counter
from datetime import UTC, date, datetime
from fractions import Fraction
from pathlib import Path

from django.conf import settings
from django.db import connection, transaction

from . import cohort_accounting, external_evidence, privacy_accounting
from .cohort_legacy import legacy_payload
from .cohort_reporting import DEFINITIONS_VERSION, family_payload
from .models import (
    AnalyticsCohortRelease,
    AnalyticsCohortSnapshot,
    AnalyticsMonthlyPublication,
    AnalyticsPrivacyRelease,
    Institution,
)

SCHEMA = "clarus.ledger-anchor.v1"


def digest(value):
    return hashlib.sha256(
        json.dumps(
            value, sort_keys=True, separators=(",", ":"), default=str, allow_nan=False
        ).encode()
    ).hexdigest()


def stamp(value):
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def ledger_lock():
    """Writers/recovery: Institution first, then this global transaction lock.

    Coverage advisory precedes ledger advisory, including v4 and recovery.
    Evidence validation and the draw remain serialized until the enclosing DB
    commit. External appends are separate effects, not a distributed transaction.
    Never acquire Institution after this lock.
    """
    from apps.conversations.knowledge_gap_coverage import coverage_lock

    coverage_lock()
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s)", [1900701])


def build_manifest():
    """Candidate contains only accounting fingerprints and snapshot provenance.

    Caller uses a repeatable-read transaction for an export/audit, or holds the
    publication lock for a write. No cells or snapshot payloads leave the DB.
    """
    entries = []
    for model, kind in (
        (AnalyticsPrivacyRelease, "v4"),
        (AnalyticsCohortRelease, "cohort"),
    ):
        for row in model.objects.order_by("institution_id", "month", "pk").values():
            key = {
                "kind": kind,
                "institution": row["institution_id"],
                "month": row["month"].isoformat(),
                "family": row.get("family", "v4"),
            }
            if kind == "cohort":
                snapshots = AnalyticsCohortSnapshot.objects.filter(release_id=row["id"])
            else:
                snapshots = AnalyticsMonthlyPublication.objects.filter(
                    institution_id=row["institution_id"], month=row["month"]
                )
            evidence = []
            for snapshot in snapshots.order_by("definitions_version"):
                item = {
                    "definitions_version": snapshot.definitions_version,
                    "payload_sha256": digest(snapshot.payload),
                    "published_at": stamp(snapshot.published_at),
                }
                if kind == "v4":
                    item["policy_version"] = snapshot.policy_version
                evidence.append(item)
            entries.append(
                {**key, "release_sha256": digest(row), "snapshots": evidence}
            )
    head = digest(
        [{k: v for k, v in item.items() if k != "snapshots"} for item in entries]
    )
    return {
        "schema": SCHEMA,
        "ledger_sha256": head,
        "entries": entries,
        "journal_id": getattr(settings, "CLARUS_ANALYTICS_INTEGRITY_JOURNAL_ID", ""),
    }


def load_trusted_anchor():
    path = getattr(settings, "CLARUS_ANALYTICS_INTEGRITY_ANCHOR", "")
    pinned = getattr(settings, "CLARUS_ANALYTICS_INTEGRITY_ANCHOR_SHA256", "")
    if not path or not pinned or len(pinned) != 64:
        raise external_evidence.ExternalEvidenceError(
            "External integrity anchor unavailable"
        )
    try:
        raw = Path(path).read_bytes()
        if hashlib.sha256(raw).hexdigest() != pinned:
            raise ValueError
        value = external_evidence.strict_json(raw)
        external_evidence.fields(value, "schema ledger_sha256 entries journal_id")
        if value["schema"] != SCHEMA:
            raise ValueError
        external_evidence.hex_digest(value["ledger_sha256"])
        if (
            type(value["journal_id"]) is not str
            or not value["journal_id"]
            or value["journal_id"] != settings.CLARUS_ANALYTICS_INTEGRITY_JOURNAL_ID
        ):
            raise ValueError
        entries = value["entries"]
        external_evidence.entries(entries)
        head = digest(
            [{k: v for k, v in item.items() if k != "snapshots"} for item in entries]
        )
        if head != value["ledger_sha256"]:
            raise ValueError
        return value
    except (OSError, ValueError, KeyError, TypeError, OverflowError):
        raise external_evidence.ExternalEvidenceError(
            "External integrity anchor invalid"
        ) from None


def require_publication_integrity(
    *, institution_id, month, family="v4", kind="v4", profile
):
    """Validate global continuity, tenant accounting, then spend a durable key.

    V4 reserves inside the same transaction after preflight but BEFORE intent.
    The manifest passed to the external protocol is the pre-reservation view.
    No RNG can occur if either external append has an uncertain result.
    """
    ledger_lock()
    anchor = load_trusted_anchor()
    result = audit_ledger(
        check_external=True, anchor=anchor, institution_id=institution_id
    )
    if result["findings"] or result["external_continuity"] != "v2_position_compared":
        raise external_evidence.ExternalEvidenceError(
            "Ledger integrity incomplete; publication fenced"
        )
    from .publication_journal import consume_intent

    manifest = build_manifest()
    if kind == "v4":
        reserved = privacy_accounting.reserve_release(
            institution_id=institution_id, month=month
        )
        if reserved is None:
            return None
        if reserved.profile != profile.as_dict():
            raise ValueError("Privacy reservation profile changed")
    return consume_intent(
        manifest=manifest,
        anchor=anchor,
        kind=kind,
        institution_id=institution_id,
        month=month,
        family=family,
        profile=profile,
    )


def complete_publication(*, attempt, release):
    """Bind original release and snapshot content before ANY enclosing commit."""
    from .publication_journal import record_result

    release.refresh_from_db()
    if isinstance(release, AnalyticsCohortRelease):
        cohort_accounting.validate_release(release)
    else:
        privacy_accounting.validate_release(release)
    record_result(
        attempt=attempt,
        manifest=build_manifest(),
        anchor=load_trusted_anchor(),
        profile=release.profile,
        charge_ratio=release.charge_ratio,
    )


def audit_ledger(*, check_external=False, anchor=None, institution_id=None):
    """Report aggregate findings only. Never repairs or certifies external trust."""
    findings = Counter()
    cohort_query = AnalyticsCohortRelease.objects.all()
    legacy_query = AnalyticsPrivacyRelease.objects.all()
    old_snapshots = AnalyticsMonthlyPublication.objects.all()
    if institution_id is not None:
        cohort_query = cohort_query.filter(institution_id=institution_id)
        legacy_query = legacy_query.filter(institution_id=institution_id)
        old_snapshots = old_snapshots.filter(institution_id=institution_id)
    releases = list(cohort_query.order_by("institution_id", "month", "family"))
    keys = Counter((r.institution_id, r.month, r.family) for r in releases)
    findings["cohort_release_duplicate"] += sum(v - 1 for v in keys.values())
    for row in releases:
        try:
            profile = cohort_accounting.validate_release(row)
            cohort_rows = [
                r for r in releases if r.institution_id == row.institution_id
            ]
            if (
                cohort_accounting.composed_cost(row.month, cohort_rows)
                > profile.ceiling
            ):
                findings["cohort_budget_exceeded"] += 1
            if cohort_accounting.has_incompatible_v1_history(
                institution_id=row.institution_id
            ):
                findings["incompatible_legacy_history"] += 1
            snapshot = AnalyticsCohortSnapshot.objects.filter(release=row).first()
            if snapshot is None:
                findings["cohort_snapshot_missing"] += 1
            elif (
                snapshot.definitions_version != DEFINITIONS_VERSION
                or snapshot.payload
                not in (
                    family_payload(row.family, row.protected_cells, profile),
                    legacy_payload(row.family, row.protected_cells, profile)
                    if row.family in {"H", "F"}
                    else None,
                )
            ):
                findings["cohort_snapshot_invalid"] += 1
        except (
            ValueError,
            TypeError,
            KeyError,
            AttributeError,
            ZeroDivisionError,
            OverflowError,
        ):
            findings["cohort_release_invalid"] += 1
    legacy = list(legacy_query.order_by("institution_id", "month"))
    legacy_keys = Counter((r.institution_id, r.month) for r in legacy)
    findings["legacy_release_duplicate"] += sum(v - 1 for v in legacy_keys.values())
    for row in legacy:
        try:
            privacy_accounting.validate_release(row)
            if row.legacy:
                findings["legacy_cost_unknown"] += 1
            else:
                from .privacy import profile_from_dict

                profile = profile_from_dict(row.profile)
                total = Fraction(1)
                for other in legacy:
                    if other.institution_id == row.institution_id and not other.legacy:
                        privacy_accounting.validate_release(other)
                        total *= Fraction(other.charge_ratio)
                if total > profile.cumulative_limit:
                    findings["legacy_budget_exceeded"] += 1
            if not AnalyticsMonthlyPublication.objects.filter(
                institution_id=row.institution_id, month=row.month
            ).exists():
                findings["legacy_snapshot_missing_unrecoverable"] += 1
        except (ValueError, TypeError, KeyError, AttributeError, ZeroDivisionError):
            findings["legacy_release_invalid"] += 1
    for snapshot in old_snapshots:
        if not any(
            r.institution_id == snapshot.institution_id and r.month == snapshot.month
            for r in legacy
        ):
            findings["legacy_snapshot_without_release"] += 1
    # A privileged operator can disable triggers. Detect missing/disabled guards,
    # without claiming this can expose a coherent rollback of the whole database.
    with connection.cursor() as cursor:
        for table in (
            AnalyticsPrivacyRelease._meta.db_table,
            AnalyticsCohortRelease._meta.db_table,
        ):
            cursor.execute(
                "SELECT tgname FROM pg_trigger WHERE tgrelid=%s::regclass AND tgenabled IN ('O','A') AND tgname IN ('analytics_release_immutable','analytics_release_truncate_guard')",
                [table],
            )
            if len(cursor.fetchall()) != 2:
                findings["ledger_guard_missing"] += 1
    continuity = "not_checked"
    if check_external:
        try:
            anchor = anchor if anchor is not None else load_trusted_anchor()
        except ValueError:
            findings["external_anchor_unavailable"] += 1
        else:
            from .publication_journal import inspect_evidence

            try:
                _, quarantined, snapshots, continuity = inspect_evidence(
                    build_manifest(), anchor
                )
                if continuity == "legacy_unattested":
                    findings["external_protocol_migration_required"] += 1
                affected = (
                    quarantined
                    if institution_id is None
                    else quarantined & {institution_id}
                )
                findings["external_institution_quarantined"] += len(affected)
                for key, code in snapshots.items():
                    if institution_id is None or key[1] == institution_id:
                        findings[code] += 1
            except ValueError:
                findings["external_evidence_invalid"] += 1
    return {
        "cohort_releases": len(releases),
        "legacy_releases": len(legacy),
        "findings": {k: v for k, v in sorted(findings.items()) if v},
        "external_checked": check_external,
        "external_continuity": continuity,
    }


@transaction.atomic
def recover_snapshot(*, institution_id, month, family):
    """Operator-only post-processing, requiring original external provenance.

    Missing v4 material is unrecoverable here. No new release, draw, refund or
    input query. Gates do not change and recovery never calls a public reader.
    """
    if (
        type(month) is not date
        or month.day != 1
        or family not in "HFT"
        or len(family) != 1
    ):
        raise ValueError("Canonical family/month required")
    Institution.objects.select_for_update().get(pk=institution_id)
    ledger_lock()
    anchor = load_trusted_anchor()
    external_findings = audit_ledger(
        check_external=True, anchor=anchor, institution_id=institution_id
    )["findings"]
    if set(external_findings) - {
        "cohort_snapshot_missing",
        "external_snapshot_missing",
        "external_protocol_migration_required",
    }:
        raise ValueError("External reconciliation incomplete")
    row = AnalyticsCohortRelease.objects.get(
        institution_id=institution_id, month=month, family=family
    )
    profile = cohort_accounting.validate_release(row)
    if profile.observation_days != 7:
        raise ValueError("Historical observation contract cannot be reconstructed")
    from .publication_journal import inspect_evidence

    expected, _, _, _ = inspect_evidence(build_manifest(), anchor)
    entry = expected.get(("cohort", institution_id, month.isoformat(), family))
    if entry is None or len(entry["snapshots"]) != 1:
        raise ValueError("Original snapshot evidence missing")
    evidence = entry["snapshots"][0]
    if evidence["definitions_version"] != DEFINITIONS_VERSION:
        raise ValueError("Unknown deterministic post-processing contract")
    payload = family_payload(family, row.protected_cells, profile)
    if digest(payload) != evidence["payload_sha256"]:
        # Only the explicitly implemented historical H/F verifier is supported.
        payload = (
            legacy_payload(family, row.protected_cells, profile)
            if family in {"H", "F"}
            else None
        )
        if payload is None or digest(payload) != evidence["payload_sha256"]:
            raise ValueError("Deterministic output does not match external evidence")
    published_at = datetime.fromisoformat(evidence["published_at"])
    if published_at.tzinfo is None or published_at < row.created_at:
        raise ValueError("Invalid original snapshot timestamp")
    existing = AnalyticsCohortSnapshot.objects.filter(release=row).first()
    if existing:
        if (
            existing.definitions_version != evidence["definitions_version"]
            or existing.payload != payload
            or existing.published_at != published_at
        ):
            raise ValueError("Existing snapshot inconsistent; never overwrite")
        return existing
    # Validate all accounting. Missing snapshots are the only tolerated finding.
    findings = audit_ledger(institution_id=institution_id)["findings"]
    if set(findings) - {"cohort_snapshot_missing"}:
        raise ValueError("Ledger integrity incomplete")
    snapshot = AnalyticsCohortSnapshot.objects.create(
        release=row,
        definitions_version=evidence["definitions_version"],
        payload=payload,
    )
    AnalyticsCohortSnapshot.objects.filter(pk=snapshot.pk).update(
        published_at=published_at
    )
    snapshot.refresh_from_db()
    return snapshot
