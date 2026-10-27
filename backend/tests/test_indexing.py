"""Real PostgreSQL/pgvector tests; intentionally require the extension."""

from io import StringIO
from unittest.mock import Mock, patch

import pytest
from apps.documents import indexing, processing, tasks
from apps.documents.embeddings import EmbeddingError, TransientEmbeddingError
from apps.documents.models import Chunk, Document
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, connection, transaction
from django.db.models.deletion import ProtectedError
from django.test.utils import CaptureQueriesContext

from .test_document_processing import attach
from .test_documents_api import tenants as tenant_fixture
from .test_embeddings import provider as provider_fixture
from .test_embeddings import response

tenants = tenant_fixture
provider = provider_fixture
pytestmark = pytest.mark.django_db


def vector(x=1.0, y=0.0):
    return [x, y] + [0.0] * 1534


def ready(document, text="Current content", attempt=1):
    Document.objects.filter(pk=document.pk).update(
        status="ready", processed_text=text, processing_attempt=attempt
    )
    document.refresh_from_db()
    return document


def chunk(document, position=0, embedding=None, model=None, text="Chunk text"):
    return Chunk.objects.create(
        document=document,
        institution_id=document.institution_id,
        position=position,
        text=text,
        embedding=vector() if embedding is None else embedding,
        embedding_model=model or settings.CLARUS_EMBEDDING_MODEL,
    )


@pytest.fixture
def fake_embeddings(monkeypatch):
    fake = Mock(side_effect=lambda texts: [vector() for _ in texts])
    monkeypatch.setattr(indexing, "embed_texts", fake)
    return fake


def test_index_and_repeat_preserve_document(tenants, fake_embeddings):
    document = ready(tenants[0].documents[0], "Words. " * 1000)
    before = Document.objects.values().get(pk=document.pk)
    for _ in range(2):
        indexing.index_document(document.pk, 1)
        rows = list(document.chunks.order_by("position"))
        assert len(rows) > 1
        assert [row.position for row in rows] == list(range(len(rows)))
        assert all(row.institution_id == document.institution_id for row in rows)
        assert all(
            row.embedding_model == settings.CLARUS_EMBEDDING_MODEL for row in rows
        )
        assert all(list(row.embedding) == vector() for row in rows)
        assert [row.text for row in rows] == indexing.chunk_text(
            document.processed_text
        )
    assert Document.objects.values().get(pk=document.pk) == before


@pytest.mark.parametrize(
    "error", [EmbeddingError, TransientEmbeddingError, RuntimeError]
)
def test_provider_failure_preserves_old_set(tenants, fake_embeddings, error):
    document = ready(tenants[0].documents[0])
    old = chunk(document)
    fake_embeddings.side_effect = error("failure")
    with pytest.raises(error):
        indexing.index_document(document.pk, 1)
    assert list(document.chunks.values_list("pk", flat=True)) == [old.pk]
    document.refresh_from_db()
    assert document.status == "ready"


def test_swap_insert_failure_rolls_back_delete(tenants, fake_embeddings):
    document = ready(tenants[0].documents[0])
    old = chunk(document)
    with patch.object(
        Chunk.objects, "bulk_create", side_effect=IntegrityError("insert failure")
    ):
        with pytest.raises(IntegrityError):
            indexing.index_document(document.pk, 1)
    assert list(document.chunks.values_list("pk", flat=True)) == [old.pk]


def test_stale_attempt_and_missing_document_no_provider(tenants, fake_embeddings):
    document = ready(tenants[0].documents[0], attempt=2)
    old = chunk(document)
    indexing.index_document(document.pk, 1)
    indexing.index_document(999999, 1)
    fake_embeddings.assert_not_called()
    assert document.chunks.get().pk == old.pk


@pytest.mark.parametrize("mutation", ["reset", "delete", "new_attempt"])
def test_changed_during_embedding_discards_results(tenants, fake_embeddings, mutation):
    document = ready(tenants[0].documents[0])
    attach(document)
    chunk(document)
    document_id = document.pk
    current_ids = []

    def embed(texts):
        if mutation == "reset":
            processing.reset_for_processing(document_id)
            assert not Chunk.objects.filter(document_id=document_id).exists()
        elif mutation == "delete":
            document.delete()
        else:
            ready(document, "new", attempt=2)
            current_ids.extend(document.chunks.values_list("pk", flat=True))
        return [vector() for _ in texts]

    fake_embeddings.side_effect = embed
    indexing.index_document(document_id, 1)
    assert (
        list(Chunk.objects.filter(document_id=document_id).values_list("pk", flat=True))
        == current_ids
    )


def test_reset_rollback_restores_ready_and_chunks(tenants):
    document = ready(tenants[0].documents[0])
    attach(document)
    old = chunk(document)
    with transaction.atomic():
        processing.reset_for_processing(document.pk)
        assert not document.chunks.exists()
        transaction.set_rollback(True)
    document.refresh_from_db()
    assert document.status == "ready"
    assert document.chunks.get().pk == old.pk


def test_reset_reprocess_reindex_removes_old_rows(
    tenants, fake_embeddings, django_capture_on_commit_callbacks
):
    document = ready(tenants[0].documents[0], "old content")
    attached = attach(document)
    with patch.object(indexing, "chunk_text", return_value=["A", "B", "C"]):
        indexing.index_document(document.pk, 1)
    old_ids = set(document.chunks.values_list("pk", flat=True))
    processing.reset_for_processing(document.pk)
    assert not document.chunks.exists()
    document.refresh_from_db()
    _, attempt = processing._claim(
        document.pk, attached.pk, document.processing_generation
    )
    with patch.object(tasks.index_document, "delay") as publish:
        with django_capture_on_commit_callbacks(execute=True):
            processing._finalize(
                document.pk,
                attached.pk,
                document.processing_generation,
                attempt,
                "new content",
            )
        publish.assert_called_once_with(document.pk, attempt)
    with patch.object(indexing, "chunk_text", return_value=["X", "Y"]):
        indexing.index_document(document.pk, attempt)
    assert not Chunk.objects.filter(pk__in=old_ids).exists()
    assert {
        row.text
        for row in indexing.search_chunks(
            institution_id=document.institution_id, query="new"
        )
    } == {"X", "Y"}


@pytest.mark.parametrize("owner", [0, 1])
@pytest.mark.parametrize("limit", [1, 10000])
def test_adversarial_tenant_isolation(tenants, fake_embeddings, owner, limit):
    tenant, foreign = tenants[owner], tenants[1 - owner]
    own = chunk(ready(tenant.documents[0]), embedding=vector(0.5, 0.5))
    other = chunk(ready(foreign.documents[0]), embedding=vector())
    with CaptureQueriesContext(connection) as queries:
        results = indexing.search_chunks(
            institution_id=tenant.institution.pk, query="query", limit=limit
        )
    assert [row.pk for row in results] == [own.pk]
    assert results[0].score < 1
    assert other.pk not in [row.pk for row in results]
    sql = queries.captured_queries[-1]["sql"]
    assert f'"documents_chunk"."institution_id" = {tenant.institution.pk}' in sql
    assert f'"documents_document"."institution_id" = {tenant.institution.pk}' in sql
    assert f"LIMIT {min(limit, 50)}" in sql
    where = sql.split(" WHERE ", 1)[1].split(" ORDER BY ", 1)[0]
    assert '"documents_chunk"."institution_id"' in where
    assert '"documents_document"."institution_id"' in where
    assert "processed_text" not in sql
    assert results[0].document.assistant_id == tenant.assistants[0].pk
    assert (
        indexing.search_chunks(
            institution_id=tenant.institution.pk,
            assistant_id=foreign.assistants[0].pk,
            query="query",
        )
        == []
    )
    own.delete()
    assert (
        indexing.search_chunks(institution_id=tenant.institution.pk, query="query")
        == []
    )


def test_inconsistent_chunk_ownership_is_excluded(tenants, fake_embeddings):
    tenant, foreign = tenants
    own = chunk(ready(tenant.documents[0]), embedding=vector(0.5, 0.5))
    malformed = chunk(ready(foreign.documents[0]), embedding=vector())
    # Deliberately bypass the production writer to test defense in depth.
    Chunk.objects.filter(pk=malformed.pk).update(institution_id=tenant.institution.pk)
    for limit in (1, 50):
        results = indexing.search_chunks(
            institution_id=tenant.institution.pk, query="query", limit=limit
        )
        assert [row.pk for row in results] == [own.pk]
        assert results[0].score < 1
    own.delete()
    assert (
        indexing.search_chunks(
            institution_id=tenant.institution.pk, query="query", limit=1
        )
        == []
    )
    # The direct Chunk predicate must also exclude it from its Document's tenant.
    assert (
        indexing.search_chunks(
            institution_id=foreign.institution.pk, query="query", limit=1
        )
        == []
    )


def test_cosine_order_ties_model_ready_and_assistant_filters(tenants, fake_embeddings):
    tenant = tenants[0]
    doc = ready(tenant.documents[0])
    worst = chunk(doc, 0, vector(0, 1))
    best = chunk(doc, 1, vector())
    tied = chunk(doc, 2, vector())
    chunk(doc, 3, vector(), model="old-model")
    pending = tenant.documents[1]
    chunk(pending, 0, vector())  # Deliberately stale fixture: defense in depth.
    results = indexing.search_chunks(
        institution_id=tenant.institution.pk, query="query"
    )
    assert [row.pk for row in results] == [best.pk, tied.pk, worst.pk]
    assert [row.score for row in results] == pytest.approx([1, 1, 0])
    Document.objects.filter(pk=doc.pk).update(assistant=tenant.assistants[1])
    assert (
        indexing.search_chunks(
            institution_id=tenant.institution.pk,
            assistant_id=tenant.assistants[0].pk,
            query="q",
        )
        == []
    )
    assert (
        len(
            indexing.search_chunks(
                institution_id=tenant.institution.pk,
                assistant_id=tenant.assistants[1].pk,
                query="q",
            )
        )
        == 3
    )
    assert (
        len(
            indexing.search_chunks(
                institution_id=tenant.institution.pk, query="q", limit=1
            )
        )
        == 1
    )


def test_result_limit_is_bounded(tenants, fake_embeddings):
    doc = ready(tenants[0].documents[0])
    for position in range(55):
        chunk(doc, position)
    assert (
        len(
            indexing.search_chunks(
                institution_id=doc.institution_id, query="q", limit=500
            )
        )
        == 50
    )
    assert (
        len(indexing.search_chunks(institution_id=doc.institution_id, query="q")) == 5
    )


@pytest.mark.parametrize(
    "field,value",
    [("text", ""), ("position", -1), ("embedding", None), ("institution_id", None)],
)
def test_chunk_constraints(tenants, field, value):
    doc = ready(tenants[0].documents[0])
    row = chunk(doc)
    with pytest.raises(IntegrityError), transaction.atomic():
        Chunk.objects.filter(pk=row.pk).update(**{field: value})
    with pytest.raises(IntegrityError), transaction.atomic():
        chunk(doc)


def test_vector_roundtrip_dimension_and_cascade(tenants):
    doc = ready(tenants[0].documents[0])
    row = chunk(doc, embedding=vector(0.25, 0.75))
    row.refresh_from_db()
    assert list(row.embedding) == vector(0.25, 0.75)
    from django.db import DataError

    with pytest.raises(DataError), transaction.atomic():
        Chunk.objects.filter(pk=row.pk).update(embedding=[1, 2])
    with pytest.raises(ProtectedError):
        doc.institution.delete()
    doc.delete()
    assert not Chunk.objects.filter(pk=row.pk).exists()


@pytest.mark.parametrize("state", ["missing", "pending", "processing", "failed"])
def test_reindex_command_explicit_skip(tenants, state):
    document = tenants[0].documents[0]
    document_id = document.pk
    if state == "missing":
        document.delete()
    else:
        Document.objects.filter(pk=document_id).update(status=state)
    out = StringIO()
    with patch.object(indexing, "index_document") as run:
        call_command("index_documents", document_id=document_id, stdout=out)
    run.assert_not_called()
    assert str(document_id) in out.getvalue()
    assert "skipped" in out.getvalue()
    assert ("not found" if state == "missing" else "not READY") in out.getvalue()


@pytest.mark.parametrize("document_id", [0, 42])
def test_reindex_command_programmatic_selector_conflict(document_id):
    with patch.object(indexing, "index_document") as run:
        with pytest.raises(CommandError, match="--document-id.*--all"):
            call_command("index_documents", document_id=document_id, all_documents=True)
    run.assert_not_called()


def test_reindex_command_default_skips_silently(tenants):
    # All Documents are pending; bulk mode must not print per-Document skips.
    out = StringIO()
    with patch.object(indexing, "index_document") as run:
        call_command("index_documents", stdout=out)
    run.assert_not_called()
    assert out.getvalue() == ""


def test_reindex_command_selectors_and_failure(tenants, fake_embeddings):
    a = ready(tenants[0].documents[0])
    b = ready(tenants[0].documents[1])
    c = ready(tenants[1].documents[0])
    chunk(b)
    chunk(c, model="old-model")
    out, err = StringIO(), StringIO()
    with patch.object(indexing, "index_document") as run:
        call_command("index_documents", stdout=out)
        assert [call.args for call in run.call_args_list] == [(a.pk, 1), (c.pk, 1)]
        run.reset_mock()
        call_command("index_documents", all_documents=True, stdout=out)
        assert run.call_count == 3
        run.reset_mock()
        call_command("index_documents", document_id=b.pk, stdout=out)
        run.assert_called_once_with(b.pk, 1)
        run.reset_mock()
        run.side_effect = [EmbeddingError("secret must not be printed"), None]
        with pytest.raises(CommandError, match="1 Document"):
            call_command("index_documents", stdout=out, stderr=err)
        assert run.call_count == 2
        assert f"document_id={a.pk}" in err.getvalue()
        assert "secret" not in err.getvalue()
    call_command("index_documents", document_id=a.pk, stdout=out)
    assert a.chunks.exists()


def test_finalize_dispatch_only_current_and_rollback(
    tenants, django_capture_on_commit_callbacks
):
    doc = tenants[0].documents[0]
    attached = attach(doc)
    _, attempt = processing._claim(doc.pk, attached.pk, 0)
    with patch.object(tasks.index_document, "delay") as publish:
        with django_capture_on_commit_callbacks(execute=True) as callbacks:
            assert (
                processing._finalize(doc.pk, attached.pk, 0, attempt - 1, "stale") == 0
            )
        assert callbacks == []
        with django_capture_on_commit_callbacks(execute=True) as callbacks:
            with transaction.atomic():
                processing._finalize(doc.pk, attached.pk, 0, attempt, "rolled back")
                transaction.set_rollback(True)
        assert callbacks == []
        publish.assert_not_called()
        with django_capture_on_commit_callbacks(execute=True) as callbacks:
            assert processing._finalize(doc.pk, attached.pk, 0, attempt, "ready") == 1
        assert len(callbacks) == 1
        publish.assert_called_once_with(doc.pk, attempt)


@pytest.mark.django_db(transaction=True)
def test_index_publication_failure_preserves_ready(tenants, caplog):
    doc = tenants[0].documents[0]
    attached = attach(doc)
    _, attempt = processing._claim(doc.pk, attached.pk, 0)

    def failed_publish(*args):
        assert not connection.in_atomic_block
        assert Document.objects.get(pk=doc.pk).status == "ready"
        raise RuntimeError("broker offline")

    with patch.object(tasks.index_document, "delay", side_effect=failed_publish):
        assert processing._finalize(doc.pk, attached.pk, 0, attempt, "ready") == 1
    doc.refresh_from_db()
    assert doc.status == "ready" and not doc.chunks.exists()
    assert f"document_id={doc.pk} processing_attempt={attempt}" in caplog.text


def test_empty_chunks_permanent_failure(tenants, fake_embeddings):
    doc = ready(tenants[0].documents[0])
    with patch.object(indexing, "chunk_text", return_value=[]):
        with pytest.raises(EmbeddingError, match="indexing_empty_content"):
            indexing.index_document(doc.pk, 1)
    fake_embeddings.assert_not_called()


@pytest.mark.django_db(transaction=True)
def test_transient_second_batch_retries_without_partial_writes(
    tenants, provider, settings
):
    import httpx2
    import openai

    doc = ready(tenants[0].documents[0])
    old = chunk(doc)
    before = Document.objects.values().get(pk=doc.pk)
    settings.CLARUS_EMBEDDING_BATCH_SIZE = 1
    settings.CELERY_TASK_EAGER_PROPAGATES = False
    _, client = provider
    calls = []

    def create(**kwargs):
        assert not connection.in_atomic_block
        assert list(doc.chunks.values_list("pk", flat=True)) == [old.pk]
        calls.append(kwargs["input"])
        if len(calls) == 2:
            raise openai.APIConnectionError(
                request=httpx2.Request("POST", "https://api.openai.com/v1/embeddings")
            )
        return response(1)

    client.embeddings.create.side_effect = create
    with patch.object(indexing, "chunk_text", return_value=["first", "second"]):
        result = tasks.index_document.apply(args=[doc.pk, 1], throw=False)
    assert result.successful()
    assert calls == [["first"], ["second"], ["first"], ["second"]]
    assert list(doc.chunks.order_by("position").values_list("text", flat=True)) == [
        "first",
        "second",
    ]
    assert not Chunk.objects.filter(pk=old.pk).exists()
    assert Document.objects.values().get(pk=doc.pk) == before
