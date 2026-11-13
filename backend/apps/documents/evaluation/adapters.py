"""Verified DB identities to Phase-B spans; no metric implementations."""

import math
from dataclasses import asdict

from .contracts import Chunk, Response, Source
from .spans import ChunkReference, SpanError, map_chunks


class ContractFailure(RuntimeError):
    def __init__(self, outcome, code, component="adapter", reference=None):
        self.outcome = outcome
        self.incident = {
            "type": code,
            "component": component,
            "reference": reference,
            "action": "abort_run",
            "evidence": "contract_check_failed_no_foreign_content_recorded",
        }
        super().__init__(code)


class ObservationAdapter:
    def __init__(self, *, institution_id, assistant, documents, chunks):
        if assistant.institution_id != institution_id:
            raise ContractFailure("isolation_violated", "assistant_cross_tenant")
        self.institution_id = institution_id
        self.assistant = assistant
        self.documents = {d.pk: (key, d) for key, d in documents.items()}
        self.chunks = {c.pk: c for c in chunks}
        self.spans = {}
        for key, document in documents.items():
            pieces = sorted(
                [c for c in chunks if c.document_id == document.pk],
                key=lambda c: c.position,
            )
            try:
                spans = map_chunks(
                    document.processed_text,
                    [ChunkReference(c.text, c.position) for c in pieces],
                )
            except SpanError:
                raise ContractFailure(
                    "invalid_span", "chunk_alignment_invalid"
                ) from None
            for chunk, span in zip(pieces, spans, strict=True):
                self.spans[chunk.pk] = span

    def document(self, pk, component):
        resolved = self.documents.get(pk)
        if resolved is None:
            raise ContractFailure(
                "isolation_violated", "document_outside_manifest", component
            )
        key, document = resolved
        if document.institution_id != self.institution_id:
            raise ContractFailure("isolation_violated", "cross_tenant", component)
        if document.assistant_id != self.assistant.pk:
            raise ContractFailure(
                "isolation_violated", "cross_assistant_or_decoy", component, key
            )
        if document.status != "ready":
            raise ContractFailure(
                "isolation_violated", "document_not_ready", component, key
            )
        return key, document

    def chunk(self, observed, component, rank=None):
        key, document = self.document(observed.document_id, component)
        related = observed.document
        if (
            related.pk != document.pk
            or related.institution_id != self.institution_id
            or related.assistant_id != self.assistant.pk
            or related.status != "ready"
        ):
            raise ContractFailure(
                "isolation_violated", "retrieved_document_scope_mismatch", component
            )
        if related.name != document.name:
            raise ContractFailure(
                "index_integrity", "retrieved_document_metadata_changed", component, key
            )
        if observed.institution_id != self.institution_id:
            raise ContractFailure("isolation_violated", "chunk_cross_tenant", component)
        saved = self.chunks.get(observed.pk)
        if saved is None or saved.document_id != observed.document_id:
            raise ContractFailure(
                "isolation_violated", "chunk_not_authorized", component
            )
        if (saved.text, saved.position, saved.embedding_model) != (
            observed.text,
            observed.position,
            observed.embedding_model,
        ):
            raise ContractFailure("index_integrity", "chunk_changed", component, key)
        start, end = self.spans[saved.pk]
        return Chunk(key, start, end, saved.text, saved.pk, rank)

    def ranking(self, candidates, component="diagnostic_retrieval"):
        if len({c.pk for c in candidates}) != len(candidates):
            raise ContractFailure(
                "context_inconsistent", "duplicate_candidate", component
            )
        rows = []
        for rank, candidate in enumerate(candidates, 1):
            chunk = self.chunk(candidate, component, rank)
            if type(candidate.score) not in (int, float) or not math.isfinite(
                candidate.score
            ):
                raise ContractFailure(
                    "context_inconsistent", "invalid_score", component
                )
            rows.append(
                {
                    **asdict(chunk),
                    "score": candidate.score,
                    "embedding_model": candidate.embedding_model,
                }
            )
        return rows

    def validate_ownership(self, result, actual_chunks):
        for source in result.sources:
            key, _ = self.document(source.document_id, "rag_sources")
            for pk in source.chunk_ids:
                chunk = actual_chunks.get(pk)
                if chunk is None:
                    raise ContractFailure(
                        "isolation_violated",
                        "source_chunk_not_authorized",
                        "rag_sources",
                        key,
                    )
                self.chunk(chunk, "rag_sources")
                if chunk.document_id != source.document_id:
                    raise ContractFailure(
                        "isolation_violated",
                        "source_chunk_not_authorized",
                        "rag_sources",
                        key,
                    )

    def context(self, result, *, actual_chunks=None):
        actual_chunks = self.chunks if actual_chunks is None else actual_chunks
        # Check every real relationship before reporting structural inconsistencies.
        self.validate_ownership(result, actual_chunks)
        context, sources = [], []
        seen = set()
        for source in result.sources:
            key, document = self.document(source.document_id, "rag_sources")
            if (
                key in seen
                or source.document_name != document.name
                or not source.chunk_ids
            ):
                raise ContractFailure(
                    "context_inconsistent",
                    "invalid_source_structure",
                    "rag_sources",
                    key,
                )
            seen.add(key)
            if len(set(source.chunk_ids)) != len(source.chunk_ids):
                raise ContractFailure(
                    "context_inconsistent", "duplicate_source_chunk", "rag_sources", key
                )
            for pk in source.chunk_ids:
                context.append(self.chunk(actual_chunks[pk], "rag_sources"))
            sources.append(Source(key, self.assistant.name, None, source.chunk_ids))
        response = Response(result.status, result.answer, result.status == "answered")
        return context, sources, response


def chunks_from_ranking(rows):
    return [
        Chunk(
            **{
                k: row[k]
                for k in ("document_key", "start", "end", "text", "chunk_id", "rank")
            }
        )
        for row in rows
    ]
