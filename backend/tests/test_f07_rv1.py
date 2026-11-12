"""RV1/F-01: real processes, explicit barriers and observed PostgreSQL waits.

Legacy/stale mutations are child-local substitutions, never source edits.
"""

import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from io import StringIO
from pathlib import Path
from time import monotonic, sleep

import pytest
from apps.institutions import cohort_accounting
from apps.institutions.ledger_integrity import audit_ledger, build_manifest
from apps.institutions.models import (
    AnalyticsCohortRelease,
    AnalyticsCohortSnapshot,
    AnalyticsMonthlyPublication,
    AnalyticsPrivacyRelease,
    Institution,
)
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import OperationalError, connection, transaction

from .test_cohort_publication import enabled as enabled
from .test_f07_remediation import MONTH, publish
from .test_f07_remediation import authority as authority
from .test_f07_remediation import external_checkpoint as external_checkpoint
from .test_institution_users_api import institution_env as institution_env

pytestmark = pytest.mark.django_db(transaction=True)


def send(child, message):
    child.stdin.write(message + "\n")
    child.stdin.flush()


def receive(child, expected):
    executor = ThreadPoolExecutor(max_workers=1)
    try:
        value = executor.submit(child.stdout.readline).result(timeout=25).strip()
        assert value == expected, value
    finally:
        executor.shutdown(wait=False, cancel_futures=True)


def finish(child):
    out, err = child.communicate(timeout=30)
    assert child.returncode == 0, (out, err)
    result = json.loads(out)
    assert result["remaining_locks"] == 0
    assert result["atomic"] is False
    assert result["lock_timeout"] == "0"
    return result


@contextmanager
def process(
    tmp_path, authority, institution, *, operation="writer", index=0, **options
):
    config = tmp_path / f"rv1-{index}.json"
    config.write_text(
        json.dumps(
            {
                "evidence": authority,
                "institution": institution,
                "operation": operation,
                "draw_log": str(tmp_path / "rv1-draws.log"),
                **options,
            }
        )
    )
    child = subprocess.Popen(
        [
            sys.executable,
            str(Path(__file__).with_name("f07_rv1_worker.py")),
            str(config),
        ],
        env={
            **os.environ,
            "DB_NAME": connection.settings_dict["NAME"],
            "PGAPPNAME": f"clarus-rv1-{index}",
        },
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        receive(child, "ready")
        send(child, "go")
        yield child
    finally:
        if child.poll() is None:
            child.kill()
        child.communicate(timeout=10)


def wait_for_lock(index, *, granted=False):
    deadline = monotonic() + 15
    while monotonic() < deadline:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT 1 FROM pg_locks l JOIN pg_stat_activity a ON a.pid=l.pid "
                "WHERE a.application_name=%s AND a.datname=current_database() "
                "AND l.locktype='advisory' AND l.classid=0 AND l.objid=1900701 "
                "AND l.granted=%s",
                [f"clarus-rv1-{index}", granted],
            )
            if cursor.fetchone():
                return
        sleep(0.01)  # Poll observed state; elapsed time never proves interleaving.
    raise AssertionError("Expected global advisory lock state not observed")


def state(authority):
    return {
        "rows": [
            list(model.objects.order_by("pk").values())
            for model in (
                AnalyticsCohortRelease,
                AnalyticsCohortSnapshot,
                AnalyticsPrivacyRelease,
                AnalyticsMonthlyPublication,
                Institution,
            )
        ],
        "files": {
            name: Path(authority[name]).read_bytes()
            for name in ("ANCHOR", "JOURNAL", "POSITION")
        },
        "manifest": build_manifest(),
        "findings": audit_ledger(check_external=True),
    }


def assert_committed(authority, tmp_path, expected=1):
    rows = list(AnalyticsCohortRelease.objects.all())
    assert len(rows) == AnalyticsCohortSnapshot.objects.count() == expected
    assert (tmp_path / "rv1-draws.log").read_text().splitlines() == ["sampler"] * (
        3 * expected
    )
    for row in rows:
        profile = cohort_accounting.validate_release(row)
        assert cohort_accounting.composed_cost(MONTH, [row]) == profile.cost("H")
    assert len(Path(authority["JOURNAL"]).read_bytes().splitlines()) == 1 + 2 * expected
    assert audit_ledger(check_external=True)["findings"] == {}


@pytest.mark.parametrize("point", ["before_result", "partial_intent"])
def test_RV1_prefixed_equivalent_reproduction(
    institution_env, authority, tmp_path, point
):
    """Original unsafe audit: file collision after draw / intermediate receipt."""
    tenant = institution_env[0].institution.pk
    with process(tmp_path, authority, tenant, pause=point) as writer:
        receive(writer, point)
        wait_for_lock(0, granted=True)
        with process(
            tmp_path,
            authority,
            tenant,
            operation="audit",
            index=1,
            mutation="legacy",
            pause="audit_file" if point == "before_result" else None,
        ) as auditor:
            if point == "before_result":
                receive(auditor, "audit_file")
                send(writer, "resume")
                result = finish(writer)
                assert result["error"] == "ExternalEvidenceError"
                assert not AnalyticsCohortRelease.objects.exists()
                send(auditor, "resume")
            result = finish(auditor)
            assert result["error"] == "CommandError"
            findings = result["events"][-1]["findings"]
            if point == "before_result":
                assert findings == {"external_institution_quarantined": 1}
                assert (tmp_path / "rv1-draws.log").read_text().splitlines() == [
                    "sampler"
                ] * 3
            else:
                assert findings == {"external_evidence_invalid": 1}
                send(writer, "resume")
                assert finish(writer)["error"] is None
                assert_committed(authority, tmp_path)


@pytest.mark.parametrize("point", ["before_intent", "partial_intent", "before_result"])
def test_RV1_F01_audit_waits_and_observes_postcommit_snapshot(
    institution_env, authority, tmp_path, point
):
    tenant = institution_env[0].institution.pk
    with process(tmp_path, authority, tenant, pause=point) as writer:
        receive(writer, point)
        wait_for_lock(0, granted=True)
        assert AnalyticsCohortRelease.objects.count() == 0  # Explicit precommit view.
        with process(
            tmp_path, authority, tenant, operation="audit", index=1
        ) as auditor:
            wait_for_lock(1)
            send(writer, "resume")
            assert finish(writer)["error"] is None
            result = finish(auditor)
    assert result["error"] is None
    final = result["events"][-1]
    assert final["state"] == "completed" and final["findings"] == {}
    assert final["cohort_releases"] == 1  # Fails with snapshot fixed before waiting.
    assert final["external_continuity"] == "v2_position_compared"
    assert result["read_only"] == ["on"]
    assert result["write_rejected"] == ["25006"]
    assert_committed(authority, tmp_path)


def test_RV1_stale_snapshot_mutation_is_detected(institution_env, authority, tmp_path):
    tenant = institution_env[0].institution.pk
    with process(tmp_path, authority, tenant, pause="before_result") as writer:
        receive(writer, "before_result")
        with process(
            tmp_path, authority, tenant, operation="audit", index=1, mutation="stale"
        ) as auditor:
            wait_for_lock(1)
            send(writer, "resume")
            assert finish(writer)["error"] is None
            result = finish(auditor)
    final = result["events"][-1]
    assert result["error"] == "CommandError"
    assert final["cohort_releases"] == 0  # PostgreSQL 18 fixes snapshot before wait.
    assert final["findings"] == {"external_institution_quarantined": 1}
    assert_committed(authority, tmp_path)


def test_RV1_timeout_is_operational_and_readonly(institution_env, authority, tmp_path):
    tenant = institution_env[0].institution.pk
    with process(tmp_path, authority, tenant, pause="before_result") as writer:
        receive(writer, "before_result")
        before = state(authority)
        with process(
            tmp_path, authority, tenant, operation="audit", index=1, lock_timeout_ms=150
        ) as auditor:
            result = finish(auditor)
        assert result["error"] == "CommandError"
        final = result["events"][-1]
        assert final["state"] == "failed" and final["code"] == "concurrency"
        assert "findings" not in final and result["read_only"] == []
        assert state(authority) == before
        send(writer, "resume")
        assert finish(writer)["error"] is None
    assert_committed(authority, tmp_path)


@pytest.mark.parametrize("failure", [False, True])
def test_RV1_auditor_first_two_audits_and_writer(
    institution_env, authority, tmp_path, failure
):
    tenant = institution_env[0].institution.pk
    with process(
        tmp_path,
        authority,
        tenant,
        operation="audit",
        pause="audit_read",
        audit_exception=failure,
    ) as first:
        receive(first, "audit_read")
        before = state(authority)
        with process(tmp_path, authority, tenant, index=1) as writer:
            wait_for_lock(1)
            with process(
                tmp_path, authority, tenant, operation="audit", index=2
            ) as second:
                wait_for_lock(2)
                assert state(authority) == before
                send(first, "resume")
                assert finish(first)["error"] == ("CommandError" if failure else None)
                assert finish(writer)["error"] is None
                result = finish(second)
                assert result["error"] is None
                assert result["events"][-1]["cohort_releases"] == 1
    assert_committed(authority, tmp_path)


@pytest.mark.parametrize("end", ["rollback", "kill_writer", "kill_auditor"])
def test_RV1_rollback_and_process_death(institution_env, authority, tmp_path, end):
    tenant = institution_env[0].institution.pk
    if end == "kill_auditor":
        with process(
            tmp_path, authority, tenant, operation="audit", pause="audit_read"
        ) as auditor:
            receive(auditor, "audit_read")
            with process(tmp_path, authority, tenant, index=1) as writer:
                wait_for_lock(1)
                auditor.kill()
                auditor.communicate(timeout=10)
                assert finish(writer)["error"] is None
        assert_committed(authority, tmp_path)
        return
    with process(
        tmp_path, authority, tenant, pause="before_result", rollback=end == "rollback"
    ) as writer:
        receive(writer, "before_result")
        with process(
            tmp_path, authority, tenant, operation="audit", index=1
        ) as auditor:
            wait_for_lock(1)
            if end == "kill_writer":
                writer.kill()
                writer.communicate(timeout=10)
            else:
                send(writer, "resume")
                assert finish(writer)["error"] == "RuntimeError"
            result = finish(auditor)
    assert result["error"] == "CommandError"
    assert result["events"][-1]["cohort_releases"] == 0
    assert result["events"][-1]["findings"] == {"external_institution_quarantined": 1}
    assert not AnalyticsCohortRelease.objects.exists()
    before = (tmp_path / "rv1-draws.log").read_bytes()
    with pytest.raises(ValueError):
        publish(institution_env[0])
    assert (tmp_path / "rv1-draws.log").read_bytes() == before


def test_RV1_readonly_repeated_audits_and_batch(institution_env, authority, tmp_path):
    tenant = institution_env[0].institution.pk
    with process(
        tmp_path, authority, tenant, operation="batch", pause="before_result"
    ) as batch:
        receive(batch, "before_result")
        with process(
            tmp_path, authority, tenant, operation="audit", index=1
        ) as auditor:
            wait_for_lock(1)
            send(batch, "resume")
            # Same hook pauses the second institution in the batch as well.
            receive(batch, "before_result")
            send(batch, "resume")
            assert finish(batch)["error"] is None
            assert finish(auditor)["error"] is None
    assert_committed(authority, tmp_path, expected=2)
    before = state(authority)
    for index in range(3):
        with process(
            tmp_path, authority, tenant, operation="audit", index=10 + index
        ) as auditor:
            assert finish(auditor)["error"] is None
        assert state(authority) == before


def test_RV1_file_contention_remains_failclosed(institution_env, authority, tmp_path):
    tenant = institution_env[0].institution.pk
    before = state(authority)
    with process(tmp_path, authority, tenant, operation="file") as holder:
        receive(holder, "file_locked")
        with process(
            tmp_path, authority, tenant, operation="audit", index=1
        ) as auditor:
            result = finish(auditor)
        assert result["error"] == "CommandError"
        assert result["events"][-1]["findings"] == {"external_evidence_invalid": 1}
        send(holder, "resume")
        assert finish(holder)["error"] is None
    # Windows byte-range locks also forbid read_bytes() during the hold.
    assert state(authority) == before
    # No file wait/retry was added: an out-of-protocol holder remains fail-closed.
    assert audit_ledger(check_external=True)["findings"] == {}


def test_RV1_rejects_existing_transactions(institution_env, authority):
    for atomic in (False, True):
        if atomic:
            with transaction.atomic(), pytest.raises(CommandError):
                call_command("audit_analytics_ledger", stdout=StringIO())
        else:
            connection.set_autocommit(False)
            try:
                with pytest.raises(CommandError):
                    call_command("audit_analytics_ledger", stdout=StringIO())
            finally:
                connection.rollback()
                connection.set_autocommit(True)


@pytest.mark.parametrize("phase", ["acquisition", "query"])
def test_RV1_postgresql_cancellation_releases_session(
    institution_env, authority, tmp_path, phase
):
    tenant = institution_env[0].institution.pk

    def cancel(index, wait_event):
        deadline = monotonic() + 10
        while monotonic() < deadline:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT pid FROM pg_stat_activity WHERE application_name=%s "
                    "AND datname=current_database() AND wait_event=%s",
                    [f"clarus-rv1-{index}", wait_event],
                )
                row = cursor.fetchone()
                if row:
                    cursor.execute("SELECT pg_cancel_backend(%s)", [row[0]])
                    assert cursor.fetchone()[0]
                    return
            sleep(0.01)
        raise AssertionError("Cancellation target did not reach expected SQL wait")

    if phase == "acquisition":
        with process(tmp_path, authority, tenant, pause="before_result") as writer:
            receive(writer, "before_result")
            with process(
                tmp_path, authority, tenant, operation="audit", index=1
            ) as auditor:
                wait_for_lock(1)
                cancel(1, "advisory")
                result = finish(auditor)
            send(writer, "resume")
            assert finish(writer)["error"] is None
        assert_committed(authority, tmp_path)
    else:
        before = state(authority)
        with process(
            tmp_path, authority, tenant, operation="audit", pause="audit_query"
        ) as auditor:
            receive(auditor, "audit_query")
            send(auditor, "resume")
            cancel(0, "PgSleep")
            result = finish(auditor)
        assert state(authority) == before
    assert result["error"] == "CommandError"
    assert result["events"][-1]["code"] == "concurrency"
    assert "findings" not in result["events"][-1]


@pytest.mark.parametrize("phase", ["read", "commit", "unlock"])
def test_RV1_connection_reuse_after_failure(
    institution_env, authority, monkeypatch, phase
):
    from apps.institutions.management.commands import audit_analytics_ledger as command

    before = state(authority)
    session = connection.connection
    original_commit = connection.commit
    commits = 0

    def commit():
        nonlocal commits
        commits += 1
        if commits == 2:
            raise OperationalError("controlled read transaction commit failure")
        return original_commit()

    def execute(execute, sql, params, many, context):
        if "pg_advisory_unlock" in sql:
            raise RuntimeError("controlled unlock failure")
        return execute(sql, params, many, context)

    output = StringIO()
    with monkeypatch.context() as patch:
        if phase == "read":

            def fail(**kwargs):
                raise RuntimeError("controlled read failure")

            patch.setattr(command, "audit_ledger", fail)
        elif phase == "commit":
            patch.setattr(connection, "commit", commit)
        if phase == "unlock":
            with connection.execute_wrapper(execute), pytest.raises(CommandError):
                call_command("audit_analytics_ledger", stdout=output)
        else:
            with pytest.raises(CommandError):
                call_command("audit_analytics_ledger", stdout=output)
    assert "findings" not in json.loads(output.getvalue().splitlines()[-1])
    if phase == "unlock":
        assert connection.connection is None
    else:
        assert connection.connection is session
    # Reuse the Django wrapper; no session locks or transaction settings leak.
    call_command("audit_analytics_ledger", stdout=StringIO())
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT count(*) FROM pg_locks WHERE pid=pg_backend_pid() AND locktype='advisory'"
        )
        assert cursor.fetchone()[0] == 0
        cursor.execute("SHOW lock_timeout")
        assert cursor.fetchone()[0] == "0"
        cursor.execute("SHOW statement_timeout")
        assert cursor.fetchone()[0] == "0"
    assert state(authority) == before
