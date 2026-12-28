"""Trusted Chunk writer and institution-scoped exact semantic search."""

import logging
import os
from uuid import uuid4

from config.observability.events import (
    bind_context,
    emit,
    exception_fields,
    scoped_context,
)
from config.observability.operations import Stages, retry_pending
from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.utils import timezone
from pgvector.django import CosineDistance

from .chunking import chunk_text
from .embeddings import EmbeddingError, TransientEmbeddingError, embed_texts
from .limits import DocumentProcessingError, check_chunks, check_text
from .models import CLEAR_RECOVERY, Chunk, Document

logger = logging.getLogger(__name__)


def dispatch_after_commit(document_id: int, processing_attempt: int):
    def publish():
        from config.observability.jobs import publish as publish_task

        from .tasks import index_document

        publish_task(
            index_document,
            document_id,
            processing_attempt,
            logger=logger,
            legacy_message=f"Indexing publication failed: document_id={document_id} processing_attempt={processing_attempt}",
            document_id=document_id,
            processing_attempt=processing_attempt,
        )

    transaction.on_commit(publish, robust=True)


def _claim_index(current, snapshot, revision, redelivered):
    if not snapshot["index_status"]:
        return current if revision in (None, 0) else None

    with transaction.atomic():
        document = current.select_for_update().first()
        if document is None:
            return None
        if revision is not None and document.index_revision != revision:
            return None
        changes = {}
        if document.index_status == Document.IndexStatus.RUNNING:
            # Preserve native broker redelivery. A previous worker may still be
            # alive, so renew the write fence and debit each extra provider run.
            try:
                cap = int(os.environ.get("CLARUS_RECONCILE_MAX_RECOVERIES", "3"))
            except ValueError:
                cap = 0
            if (
                revision is None
                or not redelivered
                or not 1 <= cap <= 86400
                or document.recovery_count >= cap
            ):
                return None
            changes["recovery_count"] = F("recovery_count") + 1
        elif (
            revision is not None
            and document.index_status != Document.IndexStatus.PENDING
        ):
            return None
        claim_token = uuid4()
        current.update(
            index_status=Document.IndexStatus.RUNNING,
            index_revision=document.index_revision
            if revision is not None
            else document.index_revision + 1,
            index_claim_token=claim_token,
            index_since=timezone.now(),
            **CLEAR_RECOVERY,
            **changes,
        )
    return current.filter(
        index_status=Document.IndexStatus.RUNNING, index_claim_token=claim_token
    )


def index_document(
    document_id: int, processing_attempt: int, *, revision=None, redelivered=False
):
    with scoped_context(document_id=document_id, processing_attempt=processing_attempt):
        stages = Stages()
        result, failure, code, recovery = "unknown", None, None, "none"
        chunk_count = None
        managed = None
        try:
            with stages.stage("claim"):
                current = Document.objects.filter(
                    pk=document_id,
                    status=Document.Status.READY,
                    processing_attempt=processing_attempt,
                )
                snapshot = current.values(
                    "processed_text",
                    "institution_id",
                    "processing_generation",
                    "index_status",
                ).first()
                if snapshot is None:
                    result = "obsolete"
                    return
                bind_context(
                    institution_id=snapshot["institution_id"],
                    processing_generation=snapshot["processing_generation"],
                )
                current = _claim_index(current, snapshot, revision, redelivered)
                if current is None:
                    result = "obsolete"
                    return
                managed = current if snapshot["index_status"] else None
            with stages.stage("index_chunk"):
                try:
                    pieces = check_chunks(
                        chunk_text(check_text(snapshot["processed_text"]))
                    )
                except DocumentProcessingError:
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
                                index_status=Document.IndexStatus.FAILED,
                                index_since=None,
                                index_claim_token=None,
                            )
                    raise
                if not pieces:
                    raise EmbeddingError("indexing_empty_content")
                chunk_count = len(pieces)
            with stages.stage("embed"):
                vectors = embed_texts(pieces)
            with stages.stage("index_write"):
                with transaction.atomic():
                    document = (
                        current.select_for_update().only("pk", "institution_id").first()
                    )
                    if document is None:
                        result = "obsolete"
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
                    if managed is not None:
                        managed.update(
                            index_status=Document.IndexStatus.DONE,
                            index_since=None,
                            index_claim_token=None,
                        )
            result = "success"
        except Exception as error:
            failure, result, recovery = error, "failure", "reindex"
            candidate = getattr(error, "code", None) or (
                error.args[0] if error.args else None
            )
            from config.observability.events import ERROR_CODES

            code = (
                candidate
                if type(candidate) is str and candidate in ERROR_CODES
                else "internal_error"
            )
            if isinstance(error, DocumentProcessingError):
                recovery = "correct_file"
            elif code == "indexing_empty_content":
                recovery = "reprocess"
            if isinstance(error, TransientEmbeddingError) and retry_pending(
                "apps.documents.tasks.index_document"
            ):
                result, recovery = "retry", "retry"
            if managed is not None:
                managed.update(
                    index_status=Document.IndexStatus.PENDING
                    if result == "retry"
                    else Document.IndexStatus.FAILED,
                    index_since=timezone.now() if result == "retry" else None,
                    index_claim_token=None,
                )
            raise
        except BaseException as error:
            failure, result, code = error, "unknown", "interrupted"
            raise
        finally:
            emit(
                "document.indexing",
                component="documents",
                outcome=result,
                level="ERROR"
                if result == "failure"
                else "WARNING"
                if result in {"retry", "unknown"}
                else "INFO",
                failed_stage=stages.current if failure is not None else None,
                error_code=code,
                recovery=recovery,
                chunk_count=chunk_count,
                **stages.fields(),
                **(exception_fields(failure) if failure is not None else {}),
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
    with scoped_context(institution_id=institution_id, assistant_id=assistant_id):
        from config.observability.turns import note

        note(failed_stage="embedding")
        stages = Stages()
        try:
            with stages.stage("embedding"):
                vector = embed_texts([query])[0]
        except Exception as error:
            emit(
                "retrieval.embedding",
                component="retrieval",
                outcome="failure",
                level="ERROR",
                duration_ms=stages.fields()["duration_ms"],
                **exception_fields(error),
            )
            raise
        emit(
            "retrieval.embedding",
            component="retrieval",
            outcome="success",
            duration_ms=stages.fields()["duration_ms"],
        )
        note(failed_stage="search")

    chunks = Chunk.objects.filter(
        institution_id=institution_id,
        document__institution_id=institution_id,
        embedding_model=settings.CLARUS_EMBEDDING_MODEL,
        document__status=Document.Status.READY,
    )
    if assistant_id is not None:
        chunks = chunks.filter(document__assistant_id=assistant_id)
    stages = Stages()
    try:
        results = list(
            chunks.select_related("document")
            .defer("document__processed_text", "embedding")
            .annotate(distance=CosineDistance("embedding", vector))
            .order_by("distance", "pk")[:limit]
        )
    except Exception as error:
        emit(
            "retrieval.search",
            component="retrieval",
            outcome="failure",
            level="ERROR",
            institution_id=institution_id,
            assistant_id=assistant_id,
            duration_ms=stages.fields()["duration_ms"],
            **exception_fields(error),
        )
        raise
    emit(
        "retrieval.search",
        component="retrieval",
        outcome="success",
        institution_id=institution_id,
        assistant_id=assistant_id,
        duration_ms=stages.fields()["duration_ms"],
    )
    for chunk in results:
        chunk.score = 1 - chunk.distance
    return results
