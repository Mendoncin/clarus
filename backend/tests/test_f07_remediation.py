"""R01/R02/TRUST: real validators, fixed base and separate simulated authority.

No downstream external_checkpoint, dynamic pin, or disabled journal authorizes
these tests. Privileged row loss probes and real pg_dump/pg_restore are distinct.
"""

import json
import os
import subprocess
import sys
from datetime import UTC, date, datetime
from io import StringIO
from pathlib import Path
from unittest.mock import Mock
from uuid import uuid4

import pytest
from apps.institutions import cohort_accounting, monthly, privacy
from apps.institutions import cohort_reporting as reporting
from apps.institutions import external_evidence as evidence
from apps.institutions import ledger_integrity as integrity
from apps.institutions import publication_journal as journal
from apps.institutions.models import (
    AnalyticsCohortRelease,
    AnalyticsCohortSnapshot,
    AnalyticsMonthlyPublication,
    AnalyticsPrivacyRelease,
)
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import OperationalError, connection, transaction
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from .analytics_db_owner import owner_maintenance
from .f07_evidence_fixtures import provision
from .privacy_fixtures import test_profile as v4_profile
from .test_cohort_publication import enabled as enabled
from .test_f05_retention import pilot as pilot
from .test_institution_users_api import institution_env as institution_env

pytestmark = pytest.mark.django_db(transaction=True)
MONTH = date(2026, 10, 1)
NOW = datetime(2027, 2, 9, tzinfo=UTC)


@pytest.fixture
def external_checkpoint():
    """Deliberately override downstream isolation: use actual protocol."""


@pytest.fixture
def authority(tmp_path, settings, enabled):
    return provision(tmp_path, settings)


@pytest.fixture
def draws(monkeypatch):
    sampler = Mock(return_value=0)
    monkeypatch.setattr(privacy, "discrete_laplace", sampler)
    return sampler


def publish(tenant, family="H", month=MONTH):
    with transaction.atomic(durable=True):
        return reporting.publish_family(
            institution_id=tenant.institution.pk, month=month, family=family, now=NOW
        )


def audit(institution=None):
    return integrity.audit_ledger(check_external=True, institution_id=institution)


def lines(authority, name="JOURNAL"):
    return Path(authority[name]).read_bytes().splitlines(keepends=True)


def forget(snapshot):
    """Privileged deletion probe, NOT a complete database restore."""
    row_id = snapshot.release_id
    snapshot.delete()
    with owner_maintenance(trigger="analytics_release_immutable"):
        AnalyticsCohortRelease.objects.filter(pk=row_id).delete()


def test_A01_A02_A04_A05_C04_sequential_fixed_base(
    institution_env, authority, draws, monkeypatch
):
    a, b = institution_env
    monkeypatch.setattr(timezone, "now", lambda: NOW)
    base = Path(authority["ANCHOR"]).read_bytes()
    mechanism = Mock(wraps=reporting.mechanism.protect_vector)
    monkeypatch.setattr(reporting.mechanism, "protect_vector", mechanism)
    first = publish(a)
    assert publish(a).pk == first.pk
    assert publish(a, "F") and publish(b)
    assert publish(a, month=date(2026, 11, 1))
    assert mechanism.call_count == 4
    assert draws.call_count == 11
    assert len(lines(authority)) == len(lines(authority, "POSITION")) == 9
    assert Path(authority["ANCHOR"]).read_bytes() == base
    assert audit()["findings"] == {}
    rows = list(AnalyticsCohortRelease.objects.filter(institution=a.institution))
    profile = reporting.configured_profile()
    assert cohort_accounting.composed_cost(MONTH, rows) == profile.cost(
        "H"
    ) * profile.cost("F")
    assert cohort_accounting.composed_cost(date(2026, 11, 1), rows) == profile.cost("H")


def test_A03_D02_D18_exact_HFT_ceiling_with_real_thematic_context(
    pilot, tmp_path, settings, monkeypatch
):
    from apps.conversations.knowledge_gap_coverage import record_transition
    from apps.institutions.cohort_privacy import p2_profile

    tenant, clock = pilot
    settings.CLARUS_ANALYTICS_COHORT_PROFILE = p2_profile().as_dict()
    clock[0] = datetime(2026, 11, 8, tzinfo=UTC)
    record_transition(workers_quiesced=True, certify_previous=True)
    clock[0] = datetime(2026, 11, 9, tzinfo=UTC)
    configured = provision(tmp_path, settings)
    sampler = Mock(return_value=0)
    monkeypatch.setattr(privacy, "discrete_laplace", sampler)
    for family in "HFT":
        assert reporting.publish_family(
            institution_id=tenant.institution.pk,
            month=MONTH,
            family=family,
            now=clock[0],
        )
    assert sampler.call_count == 10  # Three vector executions, ten cell samples.
    rows = list(AnalyticsCohortRelease.objects.all())
    assert cohort_accounting.composed_cost(MONTH, rows) == p2_profile().ceiling
    assert len(lines(configured)) == 7
    assert audit()["findings"] == {}


@pytest.mark.parametrize(
    "phase",
    [
        "before",
        "input",
        "partial",
        "cell",
        "after",
        "snapshot",
        "database",
        "gate",
        "profile",
        "outer_rollback",
        "result_uncertain",
    ],
)
def test_B01_B09_B12_B14_B15_ambiguity_never_refunds(
    institution_env, authority, draws, monkeypatch, settings, phase
):
    a, b = institution_env
    original_append = journal._append
    with monkeypatch.context() as patch:
        if phase == "before":
            patch.setattr(
                journal, "consume_intent", Mock(side_effect=ValueError("before"))
            )
        elif phase == "partial":

            def partial(stream, value):
                stream.write(b'{"partial":')
                os.fsync(stream.fileno())
                raise ValueError("partial")

            patch.setattr(journal, "_append", partial)
        elif phase == "input":
            patch.setattr(
                reporting,
                "cohort_inputs",
                Mock(side_effect=RuntimeError("inputs unavailable")),
            )
        elif phase == "cell":
            draws.side_effect = [0, RuntimeError("partial vector")]
        elif phase in {"after", "snapshot", "database"}:
            patch.setattr(
                AnalyticsCohortRelease.objects
                if phase == "after"
                else AnalyticsCohortSnapshot.objects,
                "create",
                Mock(
                    side_effect=OperationalError("db")
                    if phase == "database"
                    else RuntimeError("snapshot")
                ),
            )
        elif phase in {"gate", "profile"}:
            original_vector = reporting.mechanism.protect_vector

            def vector(*args, **kwargs):
                result = original_vector(*args, **kwargs)
                if phase == "gate":
                    settings.CLARUS_ANALYTICS_ACTIVITY_ENABLED = False
                else:
                    settings.CLARUS_ANALYTICS_COHORT_PROFILE = {
                        **settings.CLARUS_ANALYTICS_COHORT_PROFILE,
                        "version": "changed-after-draw",
                    }
                return result

            patch.setattr(reporting.mechanism, "protect_vector", vector)
        elif phase == "result_uncertain":

            def uncertain(stream, value):
                original_append(stream, value)
                if value.get("type") == "result":
                    raise ValueError("result receipt unavailable")

            patch.setattr(journal, "_append", uncertain)
        if phase in {"gate", "profile"}:
            assert publish(a) is None
        else:
            with pytest.raises((ValueError, RuntimeError, OperationalError)):
                with transaction.atomic(durable=True):
                    reporting.publish_family(
                        institution_id=a.institution.pk,
                        month=MONTH,
                        family="H",
                        now=NOW,
                    )
                    if phase == "outer_rollback":
                        raise RuntimeError("outer commit aborted")
    settings.CLARUS_ANALYTICS_ACTIVITY_ENABLED = True
    settings.CLARUS_ANALYTICS_COHORT_PROFILE = (
        evidence.strict_json(Path(authority["JOURNAL"]).read_bytes().splitlines()[1])[
            "profile"
        ]
        if phase == "profile"
        else settings.CLARUS_ANALYTICS_COHORT_PROFILE
    )
    draws.side_effect = None
    assert not AnalyticsCohortRelease.objects.exists()
    before = draws.call_count
    if phase == "before":
        assert before == 0 and len(lines(authority)) == 1
        assert publish(a)
    else:
        for family, month in [("H", MONTH), ("F", MONTH), ("H", date(2026, 11, 1))]:
            with pytest.raises(ValueError):
                publish(a, family, month)
        assert draws.call_count == before
        if phase in {"partial", "result_uncertain"}:
            with pytest.raises(ValueError):
                publish(b)
            assert "external_evidence_invalid" in audit()["findings"]
        else:
            assert "external_institution_quarantined" in audit()["findings"]
            assert publish(b)
            assert audit(b.institution.pk)["findings"] == {}


@pytest.mark.parametrize("boundary", ["journal", "position"])
def test_B03_uncertain_fsync_blocks_before_sampler(
    institution_env, authority, draws, monkeypatch, boundary
):
    a, b = institution_env
    real = os.fsync
    calls = []

    def fail(fd):
        calls.append(fd)
        if len(calls) == (1 if boundary == "journal" else 2):
            raise OSError("fsync uncertain")
        return real(fd)

    with monkeypatch.context() as patch:
        patch.setattr(os, "fsync", fail)
        with pytest.raises(ValueError):
            publish(a)
    assert draws.call_count == 0
    with pytest.raises(ValueError):
        publish(a)
    # A successful later read of both complete tails is sufficient technical
    # evidence of the persisted intent, never evidence that no draw happened.
    if boundary == "journal":
        with pytest.raises(ValueError):
            publish(b)
    else:
        assert publish(b)


def test_B10_commit_response_loss_is_idempotent(institution_env, authority, draws):
    a, _ = institution_env
    first = publish(a)
    assert publish(a).pk == first.pk
    assert draws.call_count == 3 and len(lines(authority)) == 3


def test_B11_prepared_result_survives_rollback_before_commit(
    institution_env, authority, draws
):
    a, b = institution_env
    with pytest.raises(RuntimeError):
        with transaction.atomic(durable=True):
            reporting.publish_family(
                institution_id=a.institution.pk, month=MONTH, family="H", now=NOW
            )
            assert len(lines(authority)) == 3
            raise RuntimeError("process lost before commit")
    assert not AnalyticsCohortRelease.objects.exists()
    with pytest.raises(ValueError):
        publish(a)
    assert draws.call_count == 3
    assert publish(b)


def test_B18_v4_no_reservation_no_intent(
    institution_env, authority, settings, draws, monkeypatch
):
    a, _ = institution_env
    settings.CLARUS_ANALYTICS_PRIVACY_PROFILE = v4_profile()
    patch = Mock(return_value=None)
    monkeypatch.setattr(integrity.privacy_accounting, "reserve_release", patch)
    assert (
        monthly.publish_month(institution_id=a.institution.pk, month=MONTH, now=NOW)
        is None
    )
    assert patch.call_count == 1
    assert draws.call_count == 0 and len(lines(authority)) == 1


def test_v4_sequential_and_both_history_barriers(
    institution_env, authority, settings, draws
):
    a, b = institution_env
    settings.CLARUS_ANALYTICS_PRIVACY_PROFILE = v4_profile()
    for tenant in (a, b):
        assert monthly.publish_month(
            institution_id=tenant.institution.pk, month=MONTH, now=NOW
        )
        assert publish(tenant, "F") is None
    assert draws.call_count == 8
    assert audit()["findings"] == {}
    assert AnalyticsPrivacyRelease.objects.count() == 2
    assert len(lines(authority)) == 5


@pytest.mark.parametrize(
    "attack",
    [
        "missing",
        "partial",
        "suffix",
        "header_only",
        "middle",
        "reorder",
        "duplicate",
        "identity",
        "installation",
        "digest",
        "base",
        "sequence",
        "position_missing",
        "position_old",
        "position_partial",
        "joint_journal_db",
        "extra_field",
        "duplicate_json",
    ],
)
def test_C03_C17_global_corruption_never_localized(
    institution_env, authority, draws, attack
):
    a, b = institution_env
    original = Path(authority["JOURNAL"]).read_bytes()
    first = publish(a)
    path = Path(authority["JOURNAL"])
    content = lines(authority)
    if attack == "missing":
        path.unlink()
    elif attack == "partial":
        path.write_bytes(b"".join(content)[:-2])
    elif attack == "suffix":
        path.write_bytes(b"".join(content[:-1]))
    elif attack in {"header_only", "joint_journal_db"}:
        path.write_bytes(original)
        if attack == "joint_journal_db":
            forget(first)
    elif attack in {"middle", "reorder", "duplicate"}:
        path.write_bytes(
            b"".join(
                {
                    "middle": [content[0], content[2]],
                    "reorder": [content[0], content[2], content[1]],
                    "duplicate": content + [content[-1]],
                }[attack]
            )
        )
    elif attack.startswith("position_"):
        pos = Path(authority["POSITION"])
        if attack == "position_missing":
            pos.unlink()
        elif attack == "position_old":
            pos.write_bytes(lines(authority, "POSITION")[0])
        else:
            pos.write_bytes(pos.read_bytes()[:-3])
    elif attack == "duplicate_json":
        content[1] = content[1].replace(b'"seq":1', b'"seq":1,"seq":1')
        path.write_bytes(b"".join(content))
    else:
        index = 0 if attack in {"identity", "installation", "base"} else 1
        event = evidence.strict_json(content[index])
        if attack == "identity":
            event["journal_id"] = str(uuid4())
        elif attack == "installation":
            event["installation_id"] = str(uuid4())
        elif attack == "base":
            event["base_head"] = "0" * 64
        elif attack == "digest":
            event["sha256"] = "0" * 64
        elif attack == "sequence":
            event["seq"] = 2
        else:
            event["unexpected"] = True
        content[index] = evidence.canonical(event) + b"\n"
        path.write_bytes(b"".join(content))
    before = draws.call_count
    assert "external_evidence_invalid" in audit()["findings"]
    with pytest.raises(ValueError):
        publish(b)
    assert draws.call_count == before


def test_C01_D04_D15_lost_release_quarantines_tenant_not_installation(
    institution_env, authority, draws
):
    a, b = institution_env
    first = publish(a)
    forget(first)
    assert (
        integrity.build_manifest()["ledger_sha256"]
        == integrity.load_trusted_anchor()["ledger_sha256"]
    )
    for family in "HF":
        with pytest.raises(ValueError):
            publish(a, family)
    assert draws.call_count == 3
    assert publish(b)
    assert audit()["findings"] == {"external_institution_quarantined": 1}


def test_C14_same_key_changed_content_is_not_original(
    institution_env, authority, draws
):
    a, b = institution_env
    first = publish(a)
    with owner_maintenance(trigger="analytics_release_immutable"):
        AnalyticsCohortRelease.objects.filter(pk=first.release_id).update(
            protected_cells=[1, 0, 0]
        )
    before = draws.call_count
    with pytest.raises(ValueError):
        publish(b)
    assert draws.call_count == before
    assert "external_evidence_invalid" in audit()["findings"]


def test_C15_release_with_only_intent_never_authorizes_same_tenant(
    institution_env, authority, draws, monkeypatch
):
    a, b = institution_env
    # Inject loss of the required result write, while retaining a committed DB
    # row: this is an adversarial alternate-writer probe, not a normal path.
    with monkeypatch.context() as patch:
        patch.setattr(integrity, "complete_publication", lambda **kwargs: None)
        assert publish(a)
    with pytest.raises(ValueError):
        publish(a, "F")
    assert draws.call_count == 3
    assert publish(b)


def test_C18_all_sources_rollback_is_undetectable_external_dependency(
    institution_env, authority, draws
):
    a, _ = institution_env
    old_journal = Path(authority["JOURNAL"]).read_bytes()
    old_position = Path(authority["POSITION"]).read_bytes()
    forget(publish(a))
    # Deliberately violate independent retention of ALL trusted witnesses.
    Path(authority["JOURNAL"]).write_bytes(old_journal)
    Path(authority["POSITION"]).write_bytes(old_position)
    assert audit()["findings"] == {}
    assert publish(a)
    assert draws.call_count == 6  # Demonstrated LIMIT, never a security approval.


def test_D07_legacy_unknown_cost_is_carried_without_invention(
    institution_env, enabled, tmp_path, settings, draws
):
    a, b = institution_env
    claim = {
        "kind": "cohort",
        "institution": a.institution.pk,
        "month": MONTH.isoformat(),
        "family": "H",
        "anchor_head": "0" * 64,
        "attempt": str(uuid4()),
    }
    original = (
        evidence.canonical({"schema": journal.SCHEMA, "journal_id": "old"})
        + b"\n"
        + evidence.canonical(claim)
        + b"\n"
    )
    configured = provision(tmp_path, settings, legacy_raw=original)
    original_path = tmp_path / "preserved-v1.jsonl"
    original_path.write_bytes(original)
    assert audit()["findings"] == {"external_institution_quarantined": 1}
    for month in (MONTH, date(2026, 11, 1)):
        with pytest.raises(ValueError):
            publish(a, "F", month)
    assert draws.call_count == 0
    assert publish(b)
    header = evidence.strict_json(lines(configured)[0])
    assert header["legacy_claims"] == [claim]
    assert "profile" not in header["legacy_claims"][0]
    assert original_path.read_bytes() == original


def test_A10_D11_D12_recovery_uses_postbase_result_no_inputs_or_rng(
    institution_env, authority, draws, monkeypatch
):
    a, b = institution_env
    first = publish(a)
    assert publish(b)
    payload, published_at, release_id = (
        first.payload,
        first.published_at,
        first.release_id,
    )
    first.delete()
    monkeypatch.setattr(
        privacy, "discrete_laplace", Mock(side_effect=AssertionError("RNG"))
    )
    monkeypatch.setattr(
        reporting, "cohort_inputs", Mock(side_effect=AssertionError("private inputs"))
    )
    before = Path(authority["JOURNAL"]).read_bytes()
    for _ in range(2):
        recovered = integrity.recover_snapshot(
            institution_id=a.institution.pk, month=MONTH, family="H"
        )
        assert (recovered.payload, recovered.published_at, recovered.release_id) == (
            payload,
            published_at,
            release_id,
        )
    assert Path(authority["JOURNAL"]).read_bytes() == before
    assert AnalyticsCohortRelease.objects.count() == 2
    assert audit()["findings"] == {}


def test_E09_E10_audit_readonly_export_never_repins(
    institution_env, authority, draws, tmp_path
):
    publish(institution_env[0])
    original = Path(authority["ANCHOR"]).read_bytes()
    candidate = tmp_path / "candidate.json"
    with CaptureQueriesContext(connection) as queries:
        call_command(
            "audit_analytics_ledger", export_candidate=str(candidate), stdout=StringIO()
        )
    assert not any(
        q["sql"].lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))
        for q in queries
    )
    assert Path(authority["ANCHOR"]).read_bytes() == original
    assert candidate.read_bytes() != original
    with pytest.raises(CommandError):
        call_command(
            "audit_analytics_ledger", export_candidate=str(candidate), stdout=StringIO()
        )


def start_worker(
    tmp_path,
    authority,
    institution,
    *,
    family="H",
    operation="publish",
    index=0,
    pause_after_intent=False,
    pause_precommit=False,
):
    config = tmp_path / f"worker-{index}.json"
    draw_log = tmp_path / "process-samples.log"
    config.write_text(
        json.dumps(
            {
                "evidence": authority,
                "institution": institution,
                "month": MONTH.isoformat(),
                "family": family,
                "draw_log": str(draw_log),
                "operation": operation,
                "pause_after_intent": pause_after_intent,
                "pause_precommit": pause_precommit,
            }
        )
    )
    env = {
        **os.environ,
        "DB_NAME": connection.settings_dict["NAME"],
        "PGAPPNAME": f"clarus-f07-probe-{index}",
    }
    child = subprocess.Popen(
        [
            sys.executable,
            str(Path(__file__).with_name("f07_remediation_worker.py")),
            str(config),
        ],
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    return child


def join_workers(children):
    # Explicit ready/go barrier. communicate() supplies bounded completion and
    # consumes stderr; no sleeps are used as proof of an interleaving.
    from concurrent.futures import ThreadPoolExecutor

    executor = ThreadPoolExecutor(max_workers=len(children))
    try:
        ready = [executor.submit(child.stdout.readline) for child in children]
        assert [task.result(timeout=30).strip() for task in ready] == ["ready"] * len(
            children
        )
    finally:
        executor.shutdown(wait=False, cancel_futures=True)
    results = []
    for child in children:
        child.stdin.write("go\n")
        child.stdin.flush()
    for child in children:
        out, err = child.communicate(timeout=45)
        assert child.returncode == 0, (out, err)
        results.append(json.loads(out))
    return results


@pytest.mark.parametrize("mode", ["same", "different", "families", "recover"])
def test_A06_A07_D01_D13_independent_processes(
    institution_env, authority, draws, tmp_path, mode
):
    a, b = institution_env
    if mode == "recover":
        publish(a).delete()
    children = []
    try:
        for index in range(2):
            children.append(
                start_worker(
                    tmp_path,
                    authority,
                    b.institution.pk
                    if mode == "different" and index
                    else a.institution.pk,
                    family="F" if mode == "families" and index else "H",
                    operation="recover" if mode == "recover" else "publish",
                    index=index,
                )
            )
        results = join_workers(children)
        if mode in {"same", "recover"}:
            assert results[0] == results[1]
        log = tmp_path / "process-samples.log"
        observed = len(log.read_text().splitlines()) if log.exists() else 0
        assert (
            observed == {"same": 3, "different": 6, "families": 5, "recover": 0}[mode]
        )
        assert AnalyticsCohortRelease.objects.count() == (
            1 if mode in {"same", "recover"} else 2
        )
        assert audit()["findings"] == {}
    finally:
        for child in children:
            kill_worker(child)
            child.communicate(timeout=10)


def test_A08_batch_command_without_repin(institution_env, authority, draws):
    output = StringIO()
    call_command("analytics_cohorts", month="2026-10", family="H", stdout=output)
    assert AnalyticsCohortRelease.objects.count() == 2
    assert draws.call_count == 6 and audit()["findings"] == {}


def test_A09_restart_preserves_external_continuity(
    institution_env, authority, draws, tmp_path
):
    a, b = institution_env
    assert publish(a)
    children = [start_worker(tmp_path, authority, b.institution.pk)]
    try:
        assert join_workers(children)[0]["snapshot"] is not None
        assert (tmp_path / "process-samples.log").read_text().splitlines() == [
            "sampler"
        ] * 3
        assert audit()["findings"] == {}
    finally:
        for child in children:
            kill_worker(child)
            child.communicate(timeout=10)


def test_C01_real_pg_dump_restore_keeps_authority_current(
    institution_env, authority, draws
):
    import psycopg
    from psycopg import sql

    a, _ = institution_env
    original_name = connection.settings_dict["NAME"]
    assert original_name.startswith("test_clarus_f07")
    clone = original_name + "_restore"
    assert len(clone) <= 63
    docker = "docker.exe" if os.name == "nt" else "docker"
    user = os.environ["DB_USER"]
    dump = subprocess.run(
        [
            docker,
            "exec",
            "clarus-bk012-postgres",
            "pg_dump",
            "-Fc",
            "-U",
            user,
            original_name,
        ],
        capture_output=True,
        check=True,
        timeout=45,
    ).stdout
    publish(a)
    journal_before = Path(authority["JOURNAL"]).read_bytes()
    credentials = {
        "host": "127.0.0.1",
        "port": 55432,
        "dbname": "postgres",
        "user": user,
        "password": os.environ["DB_PASSWORD"],
        "autocommit": True,
    }
    with psycopg.connect(**credentials) as admin:
        assert not admin.execute(
            "SELECT 1 FROM pg_database WHERE datname=%s", (clone,)
        ).fetchone()
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(clone)))
        try:
            subprocess.run(
                [
                    docker,
                    "exec",
                    "-i",
                    "clarus-bk012-postgres",
                    "pg_restore",
                    "--exit-on-error",
                    "-U",
                    user,
                    "-d",
                    clone,
                ],
                input=dump,
                capture_output=True,
                check=True,
                timeout=60,
            )
            connection.close()
            connection.settings_dict["NAME"] = clone
            assert AnalyticsCohortRelease.objects.count() == 0
            assert Path(authority["JOURNAL"]).read_bytes() == journal_before
            with pytest.raises(ValueError):
                publish(a)
            assert draws.call_count == 3
            assert audit()["findings"] == {"external_institution_quarantined": 1}
        finally:
            connection.close()
            connection.settings_dict["NAME"] = original_name
            admin.execute(
                sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(clone))
            )


@pytest.mark.parametrize(
    "bad",
    [
        b'{"x":1,"x":2}',
        b'{"x":NaN}',
        b'{"x":Infinity}',
        b'{"x":-Infinity}',
    ],
)
def test_strict_json_rejects_ambiguous_bytes(bad):
    with pytest.raises(ValueError):
        evidence.strict_json(bad)


@pytest.mark.parametrize(
    "field,value",
    [
        ("institution", True),
        ("institution", "1"),
        ("institution", 0),
        ("month", "20261001"),
        ("month", "2026-10-02"),
        ("family", "HH"),
        ("kind", "unknown"),
    ],
)
def test_C12_strict_disclosure_key_types(field, value):
    row = {"kind": "cohort", "institution": 1, "month": "2026-10-01", "family": "H"}
    row[field] = value
    with pytest.raises(ValueError):
        evidence.key(row)


@pytest.mark.parametrize(
    "mutation",
    [
        "cost",
        "profile",
        "coverage",
        "attempt",
        "bool_seq",
        "result_attempt",
        "extra_result",
    ],
)
def test_resealed_invalid_events_rejected_by_grammar(
    institution_env, authority, draws, mutation
):
    a, b = institution_env
    publish(a)
    header, *events = [evidence.strict_json(line) for line in lines(authority)]
    if mutation == "cost":
        events[0]["charge_ratio"] = "1"
    elif mutation == "profile":
        events[0]["profile"]["observation_days"] = True
    elif mutation == "coverage":
        events[0]["coverage"]["end"] = "2026-11-01"
    elif mutation == "attempt":
        events[0]["attempt"] = "not-uuid"
    elif mutation == "bool_seq":
        events[0]["seq"] = True
    elif mutation == "result_attempt":
        events[1]["attempt"] = str(uuid4())
    else:
        events.append(dict(events[1], seq=3, event_id=str(uuid4())))
    previous = evidence.sha(header)
    receipts = []
    for event in events:
        event["previous"] = previous
        event["sha256"] = evidence.sha(
            {k: v for k, v in event.items() if k != "sha256"}
        )
        receipts.append({"seq": event["seq"], "event_sha256": event["sha256"]})
        previous = event["sha256"]
    Path(authority["JOURNAL"]).write_bytes(
        b"\n".join(evidence.canonical(v) for v in [header, *events]) + b"\n"
    )
    pos_header = evidence.strict_json(lines(authority, "POSITION")[0])
    Path(authority["POSITION"]).write_bytes(
        b"\n".join(evidence.canonical(v) for v in [pos_header, *receipts]) + b"\n"
    )
    with pytest.raises(ValueError):
        publish(b)
    assert draws.call_count == 3
    assert "external_evidence_invalid" in audit()["findings"]


def test_unproven_extra_release_blocks_globally(institution_env, authority, draws):
    from .test_f07_ledger import protected_release

    a, b = institution_env
    protected_release(a)
    assert "external_evidence_invalid" in audit()["findings"]
    with pytest.raises(ValueError):
        publish(b)
    assert draws.call_count == 0


@pytest.mark.parametrize("claim_present", [False, True])
def test_E16_legacy_diagnostics_no_new_publication(
    institution_env, authority, draws, claim_present
):
    a, b = institution_env
    header = {"schema": journal.SCHEMA, "journal_id": authority["JOURNAL_ID"]}
    claims = (
        [
            {
                "kind": "cohort",
                "institution": a.institution.pk,
                "month": MONTH.isoformat(),
                "family": "H",
                "anchor_head": integrity.build_manifest()["ledger_sha256"],
                "attempt": str(uuid4()),
            }
        ]
        if claim_present
        else []
    )
    Path(authority["JOURNAL"]).write_bytes(
        b"\n".join(evidence.canonical(v) for v in [header, *claims]) + b"\n"
    )
    findings = audit()["findings"]
    assert "external_protocol_migration_required" in findings
    if claim_present:
        assert "external_institution_quarantined" in findings
    for tenant in (a, b):
        with pytest.raises(ValueError):
            publish(tenant)
    assert draws.call_count == 0


def test_D09_cohort_history_blocks_v4_without_consuming_intent(
    institution_env, authority, draws, settings
):
    a, _ = institution_env
    assert publish(a)
    before = Path(authority["JOURNAL"]).read_bytes()
    settings.CLARUS_ANALYTICS_PRIVACY_PROFILE = v4_profile()
    assert (
        monthly.publish_month(institution_id=a.institution.pk, month=MONTH, now=NOW)
        is None
    )
    assert not AnalyticsPrivacyRelease.objects.exists()
    assert Path(authority["JOURNAL"]).read_bytes() == before
    assert draws.call_count == 3


def test_D14_v4_missing_snapshot_unrecoverable(
    institution_env, authority, draws, settings
):
    a, _ = institution_env
    settings.CLARUS_ANALYTICS_PRIVACY_PROFILE = v4_profile()
    snapshot = monthly.publish_month(
        institution_id=a.institution.pk, month=MONTH, now=NOW
    )
    snapshot.delete()
    assert "legacy_snapshot_missing_unrecoverable" in audit()["findings"]
    with pytest.raises(ValueError):
        integrity.recover_snapshot(
            institution_id=a.institution.pk, month=MONTH, family="v4"
        )
    assert AnalyticsPrivacyRelease.objects.count() == 1
    assert AnalyticsMonthlyPublication.objects.count() == 0
    assert draws.call_count == 4


def test_missing_anchor_is_before_any_rng(institution_env, authority, draws, settings):
    settings.CLARUS_ANALYTICS_INTEGRITY_ANCHOR_SHA256 = "0" * 64
    with pytest.raises(ValueError):
        publish(institution_env[0])
    assert draws.call_count == 0
    assert not AnalyticsCohortRelease.objects.exists()
    assert len(lines(authority)) == 1


@pytest.mark.parametrize("commit_happened", [False, True])
def test_B09_B10_commit_boundary_uncertain_result(
    institution_env, authority, draws, monkeypatch, commit_happened
):
    a, b = institution_env
    real_commit = connection.commit

    def fail_commit():
        if commit_happened:
            real_commit()
        raise OperationalError("commit acknowledgement unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(connection, "commit", fail_commit)
        with pytest.raises(OperationalError):
            publish(a)
    assert len(lines(authority)) == 3
    assert AnalyticsCohortRelease.objects.count() == int(commit_happened)
    if commit_happened:
        assert publish(a)
    else:
        with pytest.raises(ValueError):
            publish(a)
    assert draws.call_count == 3
    assert publish(b)


def test_B08_thematic_revalidation_rollback_consumes_key(
    pilot, tmp_path, settings, monkeypatch
):
    from apps.conversations.knowledge_gap_coverage import record_transition

    tenant, clock = pilot
    clock[0] = datetime(2026, 11, 8, tzinfo=UTC)
    record_transition(workers_quiesced=True, certify_previous=True)
    clock[0] = datetime(2026, 11, 9, tzinfo=UTC)
    provision(tmp_path, settings)
    original = reporting.thematic_context
    count = []

    def context(**kwargs):
        count.append(True)
        return original(**kwargs) if len(count) == 1 else ()

    sampler = Mock(return_value=0)
    with monkeypatch.context() as patch:
        patch.setattr(reporting, "thematic_context", context)
        patch.setattr(privacy, "discrete_laplace", sampler)
        assert (
            reporting.publish_family(
                institution_id=tenant.institution.pk,
                month=MONTH,
                family="T",
                now=clock[0],
            )
            is None
        )
    assert len(count) == 2 and sampler.call_count == 5
    assert not AnalyticsCohortRelease.objects.exists()
    with pytest.raises(ValueError):
        publish(tenant)
    assert "external_institution_quarantined" in audit()["findings"]


def test_B16_validation_repeated_is_readonly_and_does_not_clear(
    institution_env, authority, draws, monkeypatch
):
    a, _ = institution_env
    with monkeypatch.context() as patch:
        patch.setattr(
            reporting,
            "cohort_inputs",
            Mock(side_effect=RuntimeError("abort before draw")),
        )
        with pytest.raises(RuntimeError):
            publish(a)
    original = Path(authority["JOURNAL"]).read_bytes()
    with CaptureQueriesContext(connection) as queries:
        results = [audit() for _ in range(3)]
    assert results[0] == results[1] == results[2]
    assert results[0]["findings"] == {"external_institution_quarantined": 1}
    assert not any(
        q["sql"].lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))
        for q in queries
    )
    assert Path(authority["JOURNAL"]).read_bytes() == original
    assert draws.call_count == 0
    with pytest.raises(ValueError):
        publish(a, "F")


@pytest.mark.parametrize("same_institution", [False, True])
def test_process_wait_observed_until_first_transaction_commits(
    institution_env, authority, tmp_path, same_institution
):
    from concurrent.futures import ThreadPoolExecutor
    from time import monotonic

    a, b = institution_env
    children = []
    executor = ThreadPoolExecutor(max_workers=2)
    try:
        children.append(
            start_worker(
                tmp_path, authority, a.institution.pk, index=0, pause_after_intent=True
            )
        )
        children.append(
            start_worker(
                tmp_path,
                authority,
                a.institution.pk if same_institution else b.institution.pk,
                index=1,
            )
        )
        for child in children:
            assert (
                executor.submit(child.stdout.readline).result(timeout=30).strip()
                == "ready"
            )
        first, second = children
        first.stdin.write("go\n")
        first.stdin.flush()
        assert (
            executor.submit(first.stdout.readline).result(timeout=30).strip()
            == "intent_durable"
        )
        second.stdin.write("go\n")
        second.stdin.flush()
        deadline = monotonic() + 15
        blocked = False
        while monotonic() < deadline:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT wait_event_type FROM pg_stat_activity WHERE application_name=%s AND datname=current_database()",
                    ["clarus-f07-probe-1"],
                )
                blocked = any(row[0] == "Lock" for row in cursor.fetchall())
            if blocked:
                break
        assert blocked, (
            "Second independent process never reached observable PostgreSQL lock wait"
        )
        assert AnalyticsCohortRelease.objects.count() == 0
        assert len(lines(authority)) == 2  # First intent persisted, no result/commit.
        # Reconciliation is read-only validation. It can inspect an in-flight
        # intent concurrently, but cannot mark it safe or cause a second draw.
        with CaptureQueriesContext(connection) as queries:
            assert audit()["findings"] == {"external_institution_quarantined": 1}
            assert audit()["findings"] == {"external_institution_quarantined": 1}
        assert not any(
            q["sql"].lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))
            for q in queries
        )
        first.stdin.write("resume\n")
        first.stdin.flush()
        results = []
        for child in children:
            out, err = child.communicate(timeout=45)
            assert child.returncode == 0, (out, err)
            results.append(json.loads(out))
        if same_institution:
            assert results[0] == results[1]
        assert len((tmp_path / "process-samples.log").read_text().splitlines()) == (
            3 if same_institution else 6
        )
        assert audit()["findings"] == {}
    finally:
        for child in children:
            kill_worker(child)
            child.communicate(timeout=10)
        executor.shutdown(wait=False, cancel_futures=True)


def kill_worker(child):
    """Windows venv launchers may have a child interpreter; reap the whole tree."""
    if child.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill.exe", "/PID", str(child.pid), "/T", "/F"],
            capture_output=True,
            check=True,
            timeout=15,
        )
    else:
        child.kill()
    child.wait(timeout=15)


@pytest.mark.parametrize("phase", ["intent", "prepared"])
def test_actual_process_death_keeps_key_and_budget_consumed(
    institution_env, authority, tmp_path, draws, phase
):
    from concurrent.futures import ThreadPoolExecutor

    a, b = institution_env
    child = start_worker(
        tmp_path,
        authority,
        a.institution.pk,
        pause_after_intent=phase == "intent",
        pause_precommit=phase == "prepared",
    )
    executor = ThreadPoolExecutor(max_workers=1)
    try:
        assert (
            executor.submit(child.stdout.readline).result(timeout=30).strip() == "ready"
        )
        child.stdin.write("go\n")
        child.stdin.flush()
        assert executor.submit(child.stdout.readline).result(timeout=30).strip() == (
            "intent_durable" if phase == "intent" else "prepared"
        )
        assert AnalyticsCohortRelease.objects.count() == 0
        expected_lines = 2 if phase == "intent" else 3
        assert len(lines(authority)) == expected_lines
        kill_worker(child)
        assert child.returncode != 0
        # Real process termination closes the DB connection and rolls back. A
        # bounded lock wait detects failed process cleanup instead of hanging.
        with connection.cursor() as cursor:
            cursor.execute("SET lock_timeout='5s'")
        try:
            assert AnalyticsCohortRelease.objects.count() == 0
            for family in "HF":
                with pytest.raises(ValueError):
                    publish(a, family)
            assert draws.call_count == 0
            assert publish(b)
        finally:
            with connection.cursor() as cursor:
                cursor.execute("SET lock_timeout=DEFAULT")
        log = tmp_path / "process-samples.log"
        observed = len(log.read_text().splitlines()) if log.exists() else 0
        assert observed == (0 if phase == "intent" else 3)
        assert audit()["findings"] == {"external_institution_quarantined": 1}
    finally:
        kill_worker(child)
        child.communicate(timeout=10)
        executor.shutdown(wait=False, cancel_futures=True)
