"""Trusted Chunk writer and institution-scoped exact semantic search."""

import logging

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from pgvector.django import CosineDistance

from .chunking import chunk_text
from .embeddings import EmbeddingError, embed_texts
from .limits import DocumentProcessingError, check_chunks, check_text
from .models import Chunk, Document

logger = logging.getLogger(__name__)


def dispatch_after_commit(document_id: int, processing_attempt: int):
    def publish():
        from .tasks import index_document

        try:
            index_document.delay(document_id, processing_attempt)
        except Exception:
            logger.exception(
                "Indexing publication failed: document_id=%s processing_attempt=%s",
                document_id,
                processing_attempt,
            )
            raise

    transaction.on_commit(publish, robust=True)


def _obsolete(document_id, processing_attempt):
    logger.info(
        "Obsolete indexing execution: document_id=%s processing_attempt=%s",
        document_id,
        processing_attempt,
    )


def index_document(document_id: int, processing_attempt: int):
    current = Document.objects.filter(
        pk=document_id,
        status=Document.Status.READY,
        processing_attempt=processing_attempt,
    )
    snapshot = current.values("processed_text", "institution_id").first()
    if snapshot is None:
        _obsolete(document_id, processing_attempt)
        return
    try:
        pieces = check_chunks(chunk_text(check_text(snapshot["processed_text"])))
    except DocumentProcessingError:
        # Also fence legacy READY content / direct reindex commands. Only the
        # current attempt may invalidate its index; an obsolete worker cannot.
        with transaction.atomic():
            document = current.select_for_update().first()
            if document is not None:
                Chunk.objects.filter(document_id=document_id).delete()
                current.update(
                    status=Document.Status.FAILED,
                    processing_error="content_too_large",
                    processed_text="",
                    processed_at=None,
                    updated_at=timezone.now(),
                )
        raise
    if not pieces:
        raise EmbeddingError("indexing_empty_content")
    vectors = embed_texts(pieces)
    with transaction.atomic():
        document = current.select_for_update().only("pk", "institution_id").first()
        if document is None:
            _obsolete(document_id, processing_attempt)
            return
        Chunk.objects.filter(document_id=document_id).delete()
        Chunk.objects.bulk_create(
            [
                Chunk(
                    document_id=document.pk,
                    institution_id=document.institution_id,
                    position=position,
                    text=text,
                    embedding=vector,
                    embedding_model=settings.CLARUS_EMBEDDING_MODEL,
                )
                for position, (text, vector) in enumerate(
                    zip(pieces, vectors, strict=True)
                )
            ]
        )


def search_chunks(*, institution_id: int, query: str, limit=5, assistant_id=None):
    if type(institution_id) is not int or institution_id <= 0:
        raise ValueError("institution_id must be a positive integer")
    if not isinstance(query, str):
        raise ValueError("query must be text")
    query = query.strip()
    if not query:
        return []
    if type(limit) is not int:
        raise ValueError("limit must be an integer")
    limit = max(1, min(limit, 50))
    vector = embed_texts([query])[0]
    chunks = Chunk.objects.filter(
        institution_id=institution_id,
        document__institution_id=institution_id,
        embedding_model=settings.CLARUS_EMBEDDING_MODEL,
        document__status=Document.Status.READY,
    )
    if assistant_id is not None:
        chunks = chunks.filter(document__assistant_id=assistant_id)
    results = list(
        chunks.select_related("document")
        .defer("document__processed_text", "embedding")
        .annotate(distance=CosineDistance("embedding", vector))
        .order_by("distance", "pk")[:limit]
    )
    for chunk in results:
        chunk.score = 1 - chunk.distance
    return results
