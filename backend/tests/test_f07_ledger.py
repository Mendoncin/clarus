"""External trust is simulated with disposable files, never a production backup."""

import hashlib
import json
from datetime import date
from io import StringIO
from threading import Barrier
from unittest.mock import Mock

import pytest
from apps.institutions import cohort_reporting as reporting
from apps.institutions import privacy
from apps.institutions.cohort_privacy import profile_from_dict
from apps.institutions.models import AnalyticsCohortRelease, AnalyticsCohortSnapshot
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test.utils import CaptureQueriesContext

from .cohort_privacy_fixtures import candidate
from .test_cohort_accounting import release
from .test_cohort_publication import NOW
from .test_cohort_publication import enabled as enabled
from .test_document_processing_concurrency import _join, _start
from .test_institution_users_api import institution_env as institution_env

pytestmark = pytest.mark.django_db(transaction=True)
MONTH = date(2026, 10, 1)


@pytest.fixture
def external_checkpoint():
    """Use the actual externally pinned file validator in this suite."""


def protected_release(tenant, family="H"):
    profile = profile_from_dict(candidate())
    row = AnalyticsCohortRelease.objects.create(
        institution=tenant.institution, **vars(release(profile, family=family))
    )
    snapshot = AnalyticsCohortSnapshot.objects.create(
        release=row,
        definitions_version=5,
        payload=reporting.family_payload(family, row.protected_cells, profile),
    )
    return row, snapshot


def pin_candidate(tmp_path, settings):
    from apps.institutions.ledger_integrity import build_manifest

    journal = tmp_path / "external-journal.jsonl"
    if not journal.exists():
        journal.write_text(
            json.dumps(
                {
                    "schema": "clarus.release-journal.v1",
                    "journal_id": "synthetic-independent-journal",
                }
            )
            + "\n"
        )
    settings.CLARUS_ANALYTICS_INTEGRITY_JOURNAL = str(journal)
    settings.CLARUS_ANALYTICS_INTEGRITY_JOURNAL_ID = "synthetic-independent-journal"
    value = build_manifest()
    path = tmp_path / "external-anchor.json"
    raw = json.dumps(value, sort_keys=True).encode()
    path.write_bytes(raw)
    settings.CLARUS_ANALYTICS_INTEGRITY_ANCHOR = str(path)
    settings.CLARUS_ANALYTICS_INTEGRITY_ANCHOR_SHA256 = hashlib.sha256(raw).hexdigest()
    return value


def state():
    return list(AnalyticsCohortRelease.objects.order_by("pk").values())


def test_audit_read_only_detects_missing_snapshot(institution_env):
    from apps.institutions.ledger_integrity import audit_ledger

    _, snapshot = protected_release(institution_env[0])
    with CaptureQueriesContext(connection) as queries:
        result = audit_ledger()
    assert result["findings"] == {}
    assert not any(
        q["sql"].lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))
        for q in queries
    )
    snapshot.delete()
    assert audit_ledger()["findings"]["cohort_snapshot_missing"] == 1


@pytest.mark.parametrize("family", list("HFT"))
def test_recovery_exact_no_raw_inputs_redraw_or_accounting_change(
    institution_env, tmp_path, settings, monkeypatch, family
):
    from apps.institutions.ledger_integrity import recover_snapshot

    tenant = institution_env[0]
    row, snapshot = protected_release(tenant, family)
    payload, published_at = snapshot.payload, snapshot.published_at
    pin_candidate(tmp_path, settings)
    before = state()
    snapshot.delete()
    monkeypatch.setattr(
        privacy, "discrete_laplace", Mock(side_effect=AssertionError("redraw"))
    )
    monkeypatch.setattr(
        reporting, "cohort_inputs", Mock(side_effect=AssertionError("raw inputs"))
    )
    result = recover_snapshot(
        institution_id=tenant.institution.pk, month=MONTH, family=family
    )
    assert result.payload == payload
    assert result.published_at == published_at
    assert state() == before
    assert (
        recover_snapshot(
            institution_id=tenant.institution.pk, month=MONTH, family=family
        ).pk
        == result.pk
    )
    assert AnalyticsCohortSnapshot.objects.count() == 1


def test_recovery_without_trusted_anchor_fails_closed(institution_env, settings):
    from apps.institutions.ledger_integrity import recover_snapshot

    row, snapshot = protected_release(institution_env[0])
    snapshot.delete()
    settings.CLARUS_ANALYTICS_INTEGRITY_ANCHOR = ""
    settings.CLARUS_ANALYTICS_INTEGRITY_ANCHOR_SHA256 = ""
    with pytest.raises(ValueError):
        recover_snapshot(institution_id=row.institution_id, month=MONTH, family="H")
    assert not AnalyticsCohortSnapshot.objects.exists()


def test_recovery_requires_original_snapshot_evidence(
    institution_env, settings, tmp_path
):
    from apps.institutions.ledger_integrity import recover_snapshot

    row, snapshot = protected_release(institution_env[0])
    snapshot.delete()
    pin_candidate(tmp_path, settings)  # Candidate made too late, no original metadata.
    with pytest.raises(ValueError):
        recover_snapshot(institution_id=row.institution_id, month=MONTH, family="H")
    assert not AnalyticsCohortSnapshot.objects.exists()


def test_corrupt_protected_cells_and_ledger_cost_detected(institution_env):
    from apps.institutions.ledger_integrity import audit_ledger

    from .analytics_db_owner import owner_maintenance

    row, _ = protected_release(institution_env[0])
    with owner_maintenance(trigger="analytics_release_immutable"):
        AnalyticsCohortRelease.objects.filter(pk=row.pk).update(
            protected_cells=[], charge_ratio="1"
        )
    assert audit_ledger()["findings"]["cohort_release_invalid"] >= 1


def test_restore_old_database_detected_and_publication_blocked(
    institution_env, enabled, settings, tmp_path, monkeypatch
):
    from apps.institutions.ledger_integrity import audit_ledger

    from .analytics_db_owner import owner_maintenance

    tenant = institution_env[0]
    row, snapshot = protected_release(tenant)
    pin_candidate(tmp_path, settings)
    snapshot.delete()
    with owner_maintenance(trigger="analytics_release_immutable"):
        AnalyticsCohortRelease.objects.filter(pk=row.pk).delete()
    assert (
        audit_ledger(check_external=True)["findings"]["external_ledger_mismatch"] == 1
    )
    monkeypatch.setattr(
        privacy,
        "discrete_laplace",
        Mock(side_effect=AssertionError("restored DB redrew")),
    )
    with pytest.raises(ValueError):
        reporting.publish_family(
            institution_id=tenant.institution.pk, month=MONTH, family="H", now=NOW
        )
    assert not AnalyticsCohortRelease.objects.exists()


def test_external_anchor_digest_mismatch_and_missing_block_publication(
    institution_env, enabled, settings, tmp_path, monkeypatch
):
    tenant = institution_env[0]
    pin_candidate(tmp_path, settings)
    settings.CLARUS_ANALYTICS_INTEGRITY_ANCHOR_SHA256 = "0" * 64
    monkeypatch.setattr(
        privacy, "discrete_laplace", Mock(side_effect=AssertionError("redraw"))
    )
    with pytest.raises(ValueError):
        reporting.publish_family(
            institution_id=tenant.institution.pk, month=MONTH, family="H", now=NOW
        )
    settings.CLARUS_ANALYTICS_INTEGRITY_ANCHOR = ""
    with pytest.raises(ValueError):
        reporting.publish_family(
            institution_id=tenant.institution.pk, month=MONTH, family="H", now=NOW
        )
    assert not AnalyticsCohortRelease.objects.exists()


def test_concurrent_recovery_and_publication_never_redraw(
    institution_env, enabled, settings, tmp_path, monkeypatch
):
    from apps.institutions.ledger_integrity import recover_snapshot

    tenant = institution_env[0]
    _, snapshot = protected_release(tenant)
    pin_candidate(tmp_path, settings)
    before = state()
    snapshot.delete()
    monkeypatch.setattr(
        privacy, "discrete_laplace", Mock(side_effect=AssertionError("redraw"))
    )
    barrier = Barrier(3, timeout=10)

    def recover():
        barrier.wait()
        return recover_snapshot(
            institution_id=tenant.institution.pk, month=MONTH, family="H"
        ).pk

    def publish():
        barrier.wait()
        result = reporting.publish_family(
            institution_id=tenant.institution.pk, month=MONTH, family="H", now=NOW
        )
        return result.pk if result else None

    workers = [_start(recover), _start(recover), _start(publish)]
    results = [_join(w) for w in workers]
    assert results[0] == results[1]
    assert AnalyticsCohortSnapshot.objects.count() == 1
    assert state() == before


def test_audit_command_no_external_anchor_nonzero_sanitized(institution_env, settings):
    settings.CLARUS_ANALYTICS_INTEGRITY_ANCHOR = ""
    settings.CLARUS_ANALYTICS_INTEGRITY_ANCHOR_SHA256 = ""
    output = StringIO()
    with pytest.raises(CommandError):
        call_command("audit_analytics_ledger", stdout=output)
    events = [json.loads(s) for s in output.getvalue().splitlines()]
    assert events[-1]["state"] == "failed"
    assert events[-1]["findings"]["external_anchor_unavailable"] == 1
    assert "protected_cells" not in output.getvalue()


def test_external_checkpoint_is_single_head_not_a_permanent_unlock(
    institution_env, enabled, settings, tmp_path, monkeypatch
):
    tenant = institution_env[0]
    pin_candidate(tmp_path, settings)
    draws = Mock(return_value=0)
    monkeypatch.setattr(privacy, "discrete_laplace", draws)
    first = reporting.publish_family(
        institution_id=tenant.institution.pk, month=MONTH, family="H", now=NOW
    )
    assert first is not None and draws.call_count == 3
    with pytest.raises(ValueError):
        reporting.publish_family(
            institution_id=tenant.institution.pk, month=MONTH, family="F", now=NOW
        )
    assert draws.call_count == 3
    assert AnalyticsCohortRelease.objects.count() == 1
    pin_candidate(tmp_path, settings)  # Simulated independently accepted latest head.
    assert reporting.publish_family(
        institution_id=tenant.institution.pk, month=MONTH, family="F", now=NOW
    )
    assert draws.call_count == 5


def test_recovery_refuses_missing_cells_and_does_not_refund(
    institution_env, tmp_path, settings
):
    from apps.institutions.ledger_integrity import recover_snapshot

    from .analytics_db_owner import owner_maintenance

    row, snapshot = protected_release(institution_env[0])
    snapshot.delete()
    with owner_maintenance(trigger="analytics_release_immutable"):
        AnalyticsCohortRelease.objects.filter(pk=row.pk).update(protected_cells=[])
    pin_candidate(tmp_path, settings)
    before = state()
    with pytest.raises(ValueError):
        recover_snapshot(institution_id=row.institution_id, month=MONTH, family="H")
    assert state() == before
    assert not AnalyticsCohortSnapshot.objects.exists()


def test_recovery_refuses_unpublished_period(institution_env, tmp_path, settings):
    from apps.institutions.ledger_integrity import recover_snapshot

    pin_candidate(tmp_path, settings)
    with pytest.raises(AnalyticsCohortRelease.DoesNotExist):
        recover_snapshot(
            institution_id=institution_env[0].institution.pk, month=MONTH, family="H"
        )
    assert not AnalyticsCohortRelease.objects.exists()
    assert not AnalyticsCohortSnapshot.objects.exists()


def test_draw_rollback_burns_external_intent_and_fences_all_new_publication(
    institution_env, enabled, settings, tmp_path, monkeypatch
):
    from apps.institutions.ledger_integrity import audit_ledger

    tenant = institution_env[0]
    pin_candidate(tmp_path, settings)
    draws = Mock(return_value=0)
    monkeypatch.setattr(privacy, "discrete_laplace", draws)
    monkeypatch.setattr(
        AnalyticsCohortSnapshot.objects,
        "create",
        Mock(side_effect=RuntimeError("failure after draw")),
    )
    with pytest.raises(RuntimeError):
        reporting.publish_family(
            institution_id=tenant.institution.pk, month=MONTH, family="H", now=NOW
        )
    assert not AnalyticsCohortRelease.objects.exists()
    assert draws.call_count == 3
    assert (
        audit_ledger(check_external=True)["findings"]["external_spent_intent_missing"]
        == 1
    )
    for family in "HF":
        with pytest.raises(ValueError):
            reporting.publish_family(
                institution_id=tenant.institution.pk,
                month=MONTH,
                family=family,
                now=NOW,
            )
    assert draws.call_count == 3


def test_restore_before_checkpoint_advance_still_fenced_by_external_intent(
    institution_env, enabled, settings, tmp_path, monkeypatch
):
    from apps.institutions.ledger_integrity import audit_ledger, build_manifest

    from .analytics_db_owner import owner_maintenance

    tenant = institution_env[0]
    anchor = pin_candidate(tmp_path, settings)
    monkeypatch.setattr(privacy, "discrete_laplace", Mock(return_value=0))
    snapshot = reporting.publish_family(
        institution_id=tenant.institution.pk, month=MONTH, family="H", now=NOW
    )
    row_id = snapshot.release_id
    snapshot.delete()
    with owner_maintenance(trigger="analytics_release_immutable"):
        AnalyticsCohortRelease.objects.filter(pk=row_id).delete()
    # The restored database matches the OLD checkpoint, but the external claim
    # was durably recorded before the lost publication. It must never redraw.
    assert build_manifest()["ledger_sha256"] == anchor["ledger_sha256"]
    assert (
        audit_ledger(check_external=True)["findings"]["external_spent_intent_missing"]
        == 1
    )
    monkeypatch.setattr(
        privacy, "discrete_laplace", Mock(side_effect=AssertionError("redraw"))
    )
    with pytest.raises(ValueError):
        reporting.publish_family(
            institution_id=tenant.institution.pk, month=MONTH, family="H", now=NOW
        )


def test_audit_export_is_read_only_and_does_not_overwrite_anchor(
    institution_env, settings, tmp_path
):
    protected_release(institution_env[0])
    pin_candidate(tmp_path, settings)
    path = tmp_path / "candidate.json"
    before = state()
    output = StringIO()
    with CaptureQueriesContext(connection) as queries:
        call_command(
            "audit_analytics_ledger",
            local_only=True,
            export_candidate=str(path),
            stdout=output,
        )
    assert json.loads(path.read_text())["schema"] == "clarus.ledger-anchor.v1"
    assert state() == before
    assert not any(
        q["sql"].lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))
        for q in queries
    )
    with pytest.raises(CommandError):
        call_command(
            "audit_analytics_ledger",
            local_only=True,
            export_candidate=str(path),
            stdout=StringIO(),
        )
    assert "protected_cells" not in path.read_text()


def test_publication_fence_respects_retention_lock_order(institution_env):
    """A v4-style fence cannot hold ledger while waiting on T's coverage lock."""
    from apps.conversations.knowledge_gap_coverage import coverage_lock
    from apps.institutions.ledger_integrity import ledger_lock
    from apps.institutions.models import Institution
    from django.db import transaction

    from .test_analytics_f01_concurrency import waiting_for_parent

    first, second = institution_env
    worker = None

    def other_publisher():
        with transaction.atomic():
            Institution.objects.select_for_update().get(pk=second.institution.pk)
            ledger_lock()
            coverage_lock()
        return True

    try:
        with transaction.atomic():
            Institution.objects.select_for_update().get(pk=first.institution.pk)
            coverage_lock()
            worker = _start(other_publisher)
            waiting_for_parent(worker)
            # If the other writer already holds ledger, this closes a deadlock
            # cycle. The safe order lets this holder take ledger and commit.
            ledger_lock()
    finally:
        if worker:
            assert _join(worker)
