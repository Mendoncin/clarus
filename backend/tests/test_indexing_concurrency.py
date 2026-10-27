"""Use real PostgreSQL row locks and deterministic provider fakes."""

from threading import Barrier
from unittest.mock import patch

import pytest
from apps.documents import indexing
from apps.documents.models import Chunk, Document
from django.db import connection, transaction

from .test_document_processing_concurrency import (
    _assert_waiting_on_document_select,
    _join,
    _start,
)
from .test_documents_api import tenants as tenant_fixture
from .test_indexing import ready, vector

tenants = tenant_fixture
pytestmark = pytest.mark.django_db(transaction=True)


def test_two_workers_serialize_complete_swaps(tenants):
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
                for worker in workers:
                    _assert_waiting_on_document_select(worker)
        finally:
            for worker in workers:
                _join(worker)
    rows = list(Chunk.objects.filter(document=doc).order_by("position"))
    assert [row.position for row in rows] == list(range(len(rows)))
    assert [row.text for row in rows] == indexing.chunk_text(doc.processed_text)
    assert all(list(row.embedding) == vector() for row in rows)
