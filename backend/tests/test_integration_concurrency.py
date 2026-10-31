"""Real row locks: credential capacity and exchange/emergency-revocation races."""

from time import monotonic

import pytest
from apps.integrations import credentials
from apps.integrations.models import (
    Integration,
    IntegrationCredential,
    IntegrationSession,
)
from django.db import connection, transaction

from .test_document_processing_concurrency import _join, _start
from .test_integrations import env as integration_fixture

env = integration_fixture
pytestmark = pytest.mark.django_db(transaction=True)


def assert_integration_lock(workers):
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_backend_pid()")
        holder = cursor.fetchone()[0]
        for worker in workers:
            assert worker.ready.wait(timeout=3)
        deadline = monotonic() + 4
        while monotonic() < deadline:
            for worker in workers:
                if worker.result.done():
                    worker.result.result()
                    pytest.fail("Operation completed while Integration was locked")
            cursor.execute("SELECT pg_stat_clear_snapshot()")
            cursor.execute(
                "SELECT pid, query, pg_blocking_pids(pid) FROM pg_stat_activity WHERE pid = ANY(%s)",
                [[worker.pid for worker in workers]],
            )
            rows = cursor.fetchall()
            if len(rows) == len(workers) and all(blockers for _, _, blockers in rows):
                graph = {pid: set(blockers) for pid, _, blockers in rows}
                for pid, query, _ in rows:
                    assert (
                        query.upper().startswith("SELECT")
                        and "FOR UPDATE" in query.upper()
                    )
                    assert '"integrations_integration"' in query
                    pending, seen = [pid], set()
                    while pending:
                        current = pending.pop()
                        if current not in seen:
                            seen.add(current)
                            pending.extend(graph.get(current, set()) - seen)
                    assert holder in seen
                return
            workers[0].done.wait(timeout=0.01)
    pytest.fail("Expected SELECT FOR UPDATE on the parent Integration")


def test_concurrent_credential_creation_cannot_exceed_two(env):
    assert connection.vendor == "postgresql"

    def create():
        try:
            return credentials.create_credential(env.integration)[0].pk
        except credentials.CredentialCapacity:
            return "capacity"

    workers = []
    try:
        with transaction.atomic():
            Integration.objects.select_for_update().get(pk=env.integration.pk)
            workers = [_start(create), _start(create)]
            assert_integration_lock(workers)
    finally:
        results = [_join(worker) for worker in workers]
    assert results.count("capacity") == 1
    assert (
        IntegrationCredential.objects.filter(
            integration=env.integration, revoked_at__isnull=True
        ).count()
        == 2
    )


@pytest.mark.parametrize("emergency", [False, True])
def test_issuance_waits_for_revocation_and_rechecks_credential(env, emergency):
    worker = None

    def issue():
        try:
            credentials.issue_session(
                credential=env.credential, external_user_id="employee", metadata={}
            )
        except credentials.InvalidIntegrationCredential:
            return "invalid"
        return "issued"

    try:
        with transaction.atomic():
            credentials.revoke_credential(env.credential, revoke_sessions=emergency)
            worker = _start(issue)
            assert_integration_lock([worker])
    finally:
        result = _join(worker) if worker else None
    assert result == "invalid" and not IntegrationSession.objects.exists()


def test_emergency_revocation_waits_for_exchange_then_covers_its_session(env):
    worker = None
    try:
        with transaction.atomic():
            session, _ = credentials.issue_session(
                credential=env.credential, external_user_id="employee", metadata={}
            )
            worker = _start(
                lambda: credentials.revoke_credential(
                    env.credential, revoke_sessions=True
                )
            )
            assert_integration_lock([worker])
    finally:
        if worker:
            _join(worker)
    session.refresh_from_db()
    assert session.revoked_at is not None
    with pytest.raises(credentials.InvalidIntegrationSession):
        credentials.load_session(pk=session.pk)
