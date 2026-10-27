"""Use real PostgreSQL row locks and deterministic provider fakes."""

from threading import Barrier
from time import monotonic
from unittest.mock import patch

import pytest
from apps.documents import indexing
from apps.documents.models import Chunk, Document
from django.conf import settings
from django.db import connection, transaction

from .test_document_processing_concurrency import (
    _join,
    _start,
)
from .test_documents_api import tenants as tenant_fixture
from .test_indexing import ready, vector

tenants = tenant_fixture
pytestmark = pytest.mark.django_db(transaction=True)


def _assert_document_lock_queue(workers):
    """Both Document SELECTs must wait on a dependency path to our row lock."""
    for worker in workers:
        assert worker.ready.wait(timeout=3), "Worker did not connect"
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_backend_pid()")
        holder = cursor.fetchone()[0]
        pids = [worker.pid for worker in workers]
        deadline = monotonic() + 4
        while monotonic() < deadline:
            for worker in workers:
                if worker.result.done():
                    worker.result.result()  # Propagate thread errors immediately.
                    pytest.fail("Indexer completed while the Document lock was held")
            cursor.execute("SELECT pg_stat_clear_snapshot()")
            cursor.execute(
                "SELECT pid, query, pg_blocking_pids(pid) "
                "FROM pg_stat_activity WHERE pid = ANY(%s)",
                [pids],
            )
            rows = cursor.fetchall()
            graph = {pid: set(blockers) for pid, _, blockers in rows}
            if len(graph) == len(workers) and all(graph.values()):
                for pid, query, _ in rows:
                    sql = query.upper()
                    # A later INSERT/DELETE could block without the production
                    # lock. Only a blocked Document SELECT FOR UPDATE qualifies.
                    assert sql.startswith("SELECT") and "FOR UPDATE" in sql
                    assert '"DOCUMENTS_DOCUMENT"' in sql
                    assert graph[pid] <= ({holder, *pids} - {pid})
                    pending, visited = [pid], set()
                    while pending:
                        blocker = pending.pop()
                        if blocker in visited:
                            continue
                        visited.add(blocker)
                        pending.extend(graph.get(blocker, set()) - visited)
                    assert holder in visited, "Lock queue must lead to the holder"
                assert all(not worker.done.is_set() for worker in workers)
                return graph
            if workers[0].done.wait(timeout=0.01):
                continue
    pytest.fail("Expected both Document SELECTs to wait in the holder's lock queue")


def test_two_workers_serialize_complete_swaps(tenants, record_property):
    assert connection.vendor == "postgresql"
    doc = ready(tenants[0].documents[0], "word " * 700)
    barrier = Barrier(3, timeout=5)

    def embed(texts):
        assert not connection.in_atomic_block
        barrier.wait()
        return [vector() for _ in texts]

    workers = []
    with patch.object(indexing, "embed_texts", side_effect=embed):
        try:
            with transaction.atomic():
                Document.objects.select_for_update().get(pk=doc.pk)
                workers = [
                    _start(lambda: indexing.index_document(doc.pk, 1)) for _ in range(2)
                ]
                barrier.wait()
                graph = _assert_document_lock_queue(workers)
                record_property("document_lock_graph", repr(graph))
        finally:
            # Always stop/join every thread, but do not mask a lock-assertion
            # failure with a secondary worker error during cleanup.
            for worker in workers:
                worker.thread.join(timeout=10)
            for worker in workers:
                assert not worker.thread.is_alive(), (
                    "Database worker failed to terminate"
                )
        # Successful lock assertions still require error-free workers.
        for worker in workers:
            _join(worker)
    rows = list(Chunk.objects.filter(document=doc).order_by("position"))
    assert [row.position for row in rows] == list(range(len(rows)))
    assert [row.text for row in rows] == indexing.chunk_text(doc.processed_text)
    assert all(list(row.embedding) == vector() for row in rows)
    assert all(row.embedding_model == settings.CLARUS_EMBEDDING_MODEL for row in rows)
    assert all(row.institution_id == doc.institution_id for row in rows)
