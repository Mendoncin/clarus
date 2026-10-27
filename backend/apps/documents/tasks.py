"""ID-only Celery adapters for processing and indexing boundaries."""

import logging

from celery import shared_task
from config.jobs import RETRY_POLICY

from . import indexing, processing
from .embeddings import TransientEmbeddingError

logger = logging.getLogger(__name__)


@shared_task(autoretry_for=(TransientEmbeddingError,), **RETRY_POLICY)
def index_document(document_id: int, processing_attempt: int):
    indexing.index_document(document_id, processing_attempt)


@shared_task(
    bind=True, autoretry_for=(processing.TransientProcessingError,), **RETRY_POLICY
)
def process_document(
    self, document_id: int, document_file_id: int, processing_generation: int
):
    try:
        processing.process_document(
            document_id, document_file_id, processing_generation
        )
    except processing.TransientProcessingError as error:
        if self.request.retries >= self.max_retries:
            try:
                processing.mark_failed(
                    document_id,
                    document_file_id,
                    processing_generation,
                    error.processing_attempt,
                    "storage_unavailable",
                )
            except Exception:
                logger.exception(
                    "Unable to mark exhausted storage failure: document_id=%s document_file_id=%s",
                    document_id,
                    document_file_id,
                )
        raise
