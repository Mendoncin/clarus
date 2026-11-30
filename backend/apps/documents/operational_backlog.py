"""M-11 read-only current state, independent of institutional Analytics/summary."""

from collections import Counter
from datetime import timedelta

from django.conf import settings
from django.db.models import Exists, OuterRef
from django.utils import timezone

from .models import Chunk, Document, DocumentFile


def snapshot(*, observed_processing=(), now=None):
    now = now or timezone.now()
    cutoff = now - timedelta(minutes=settings.CLARUS_DOCUMENT_STUCK_MINUTES)
    observed = set(observed_processing)
    rows = Document.objects.annotate(
        has_file=Exists(DocumentFile.objects.filter(document_id=OuterRef("pk"))),
        has_chunks=Exists(
            Chunk.objects.filter(
                document_id=OuterRef("pk"),
                embedding_model=settings.CLARUS_EMBEDDING_MODEL,
            )
        ),
    ).values(
        "pk", "status", "updated_at", "processing_generation", "has_file", "has_chunks"
    )
    counts = Counter()
    for row in rows.iterator(chunk_size=500):
        status = row["status"]
        if status == Document.Status.PENDING:
            if not row["has_file"]:
                state = "pending_no_file"
            elif (
                row["updated_at"] < cutoff
                and (row["pk"], row["processing_generation"]) not in observed
            ):
                state = "pending_with_file_no_start_observed"
            else:
                state = "pending_with_file"
        elif status == Document.Status.PROCESSING:
            state = (
                "processing_potentially_stuck"
                if row["updated_at"] < cutoff
                else "processing"
            )
        elif status == Document.Status.READY:
            state = "ready" if row["has_chunks"] else "ready_without_current_chunks"
        else:
            state = "failed"
        counts[state] += 1
    return {
        "status": "available",
        "as_of": now.isoformat(),
        "observation_scope": "matching_generation_in_input_only",
        "series": [
            {
                "name": "documents_backlog",
                "type": "gauge",
                "labels": {"state": state},
                "value": count,
            }
            for state, count in sorted(counts.items())
        ],
    }
