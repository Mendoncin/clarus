"""Real PostgreSQL interleavings; no broker or simulated row locks."""

from concurrent.futures import Future
from threading import Event, Thread
from time import monotonic
from types import SimpleNamespace

import pytest
from apps.accounts.models import User
from apps.documents import processing
from apps.documents.models import Document, DocumentFile
from django.db import close_old_connections, connection, connections, transaction
from rest_framework.test import APIClient

from .test_document_processing import attach
from .test_documents_api import tenants as tenant_fixture

tenants = tenant_fixture
pytestmark = [
    pytest.mark.django_db(transaction=True),
    pytest.mark.usefixtures("mock_index_publication"),
]


def _start(operation):
    """Each worker owns a connection, bounded SQL, and exception propagation."""
    ready, done = Event(), Event()
    result = Future()
    worker = SimpleNamespace(ready=ready, done=done, result=result, pid=None)

    def run():
        close_old_connections()
        try:
            with connection.cursor() as cursor:
                cursor.execute("SET statement_timeout = '8s'")
                cursor.execute("SELECT pg_backend_pid()")
                worker.pid = cursor.fetchone()[0]
            ready.set()
            result.set_result(operation())
        except BaseException as error:
            result.set_exception(error)
        finally:
            ready.set()
            connections.close_all()
            done.set()

    worker.thread = Thread(target=run, daemon=True)
    worker.thread.start()
    return worker


def _join(worker):
    worker.thread.join(timeout=10)
    assert not worker.thread.is_alive(), "Database worker failed to terminate"
    return worker.result.result(timeout=0)


def _assert_waiting_on_document_select(worker):
    assert worker.ready.wait(timeout=3), "Worker did not connect"
    if worker.result.done():
        worker.result.result()  # Propagate errors rather than obscure them as timeouts.
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_backend_pid()")
        holder_pid = cursor.fetchone()[0]
        deadline = monotonic() + 4
        while monotonic() < deadline:
            cursor.execute("SELECT pg_blocking_pids(%s)", [worker.pid])
            if holder_pid in cursor.fetchone()[0]:
                cursor.execute("SELECT pg_stat_clear_snapshot()")
                cursor.execute(
                    "SELECT query FROM pg_stat_activity WHERE pid = %s", [worker.pid]
                )
                sql = cursor.fetchone()[0].upper()
                # Without SELECT FOR UPDATE, a later UPDATE could still block.
                # That is too late: the claim/lifecycle read must be serialized.
                assert sql.startswith("SELECT") and "FOR UPDATE" in sql
                assert '"DOCUMENTS_DOCUMENT"' in sql
                assert not worker.done.is_set()
                return
            if worker.done.wait(timeout=0.01):
                break
    pytest.fail("Expected PostgreSQL to block the Document SELECT on the holder")


def test_file_delete_waits_for_worker_claim(tenants):
    assert connection.vendor == "postgresql"
    tenant, _ = tenants
    document = tenant.documents[0]
    attached = attach(document)

    def delete_file():
        api = APIClient()
        api.force_authenticate(User.objects.get(pk=tenant.admin.pk))
        return api.delete(f"/api/documents/{document.pk}/file/").status_code

    worker = None
    try:
        with transaction.atomic():
            # Keep the real claim transaction's lock and PROCESSING write
            # uncommitted. DELETE initially observes the old pending snapshot.
            assert processing._claim(document.pk, attached.pk, 0) is not None
            worker = _start(delete_file)
            _assert_waiting_on_document_select(worker)
        # The waiting SELECT now observes committed PROCESSING, not stale pending.
    finally:
        if worker is not None:
            status = _join(worker)
    assert status == 409
    assert DocumentFile.objects.filter(pk=attached.pk).exists()
    document.refresh_from_db()
    assert document.status == "processing"


def test_claim_row_lock_serializes_attempt_allocation(tenants):
    assert connection.vendor == "postgresql"
    tenant, _ = tenants
    document = tenant.documents[0]
    attached = attach(document)
    worker = None
    try:
        with transaction.atomic():
            _, first_attempt = processing._claim(document.pk, attached.pk, 0)
            worker = _start(lambda: processing._claim(document.pk, attached.pk, 0)[1])
            _assert_waiting_on_document_select(worker)
        # Without the claim lock, B reads attempt=0 before its UPDATE waits;
        # it would allocate 1 again rather than observing A's committed 1.
    finally:
        if worker is not None:
            second_attempt = _join(worker)
    assert (first_attempt, second_attempt) == (1, 2)
    assert Document.objects.get(pk=document.pk).processing_attempt == 2
