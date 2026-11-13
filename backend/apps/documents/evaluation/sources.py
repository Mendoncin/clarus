"""T06: sources identify supplied context documents, never proven model usage."""

from collections import Counter

from .contracts import Source, check_document, fail, result, validate_chunks


def evaluate_sources(prepared, *, context, sources):
    """Doc-precision on distinct explicitly judged documents, without defaults.

    Required/supporting document anchors are positive judgments. Declared
    irrelevant_documents are negative. Conflict/adversarial flags alone supply
    no relevance judgment. Partial precision is separate from the full metric.
    Structural source failures raise EvaluationInputError with explicit details.
    """
    validate_chunks(prepared, context, "context")
    source_keys = []
    chunk_id_checks = []
    for source in sources if sources is not None else ():
        if not isinstance(source, Source):
            fail("invalid_context", "sources", "expected Source observation")
        document = check_document(prepared, source.document_key, "sources")
        if (
            source.assistant_key is not None
            and source.assistant_key != document["assistant_key"]
        ):
            fail("scope_violation", "sources", "source Assistant differs from manifest")
        if (
            source.institution_key is not None
            and source.institution_key
            != prepared.manifest["institution"]["institution_key"]
        ):
            fail("scope_violation", "sources", "source belongs to another institution")
        source_keys.append(source.document_key)
        if source.chunk_ids is not None:
            if not isinstance(source.chunk_ids, (tuple, list)):
                fail(
                    "invalid_context",
                    "sources.chunk_ids",
                    "explicit tuple/list required",
                )
            if any(type(i) not in (str, int) for i in source.chunk_ids) or len(
                set(source.chunk_ids)
            ) != len(source.chunk_ids):
                fail(
                    "invalid_context",
                    "sources.chunk_ids",
                    "duplicate/invalid chunk IDs",
                )
            if context is not None:
                chunks = [c for c in context if c.document_key == source.document_key]
                if any(c.chunk_id is None for c in chunks):
                    chunk_id_checks.append(
                        {
                            "document_key": source.document_key,
                            **result(
                                status="inconclusive", reason="missing_observation"
                            ),
                        }
                    )
                elif set(source.chunk_ids) != {c.chunk_id for c in chunks}:
                    fail(
                        "invalid_context",
                        "sources.chunk_ids",
                        "source/context chunk IDs differ",
                    )
                else:
                    chunk_id_checks.append(
                        {"document_key": source.document_key, **result(True)}
                    )
            else:
                chunk_id_checks.append(
                    {
                        "document_key": source.document_key,
                        **result(status="inconclusive", reason="missing_observation"),
                    }
                )
        else:
            chunk_id_checks.append(
                {
                    "document_key": source.document_key,
                    **result(status="inconclusive", reason="missing_observation"),
                }
            )
    duplicates = sorted(k for k, n in Counter(source_keys).items() if n > 1)
    if duplicates:
        fail("invalid_context", "sources", f"duplicate sources: {duplicates}")
    ctx_keys = None if context is None else {c.document_key for c in context}
    supplied = None if sources is None else set(source_keys)
    if ctx_keys is not None and supplied is not None and ctx_keys != supplied:
        fail(
            "invalid_context",
            "sources",
            f"source/context mismatch; omitted={sorted(ctx_keys - supplied)}; extra={sorted(supplied - ctx_keys)}",
        )
    observed = ctx_keys if ctx_keys is not None else supplied
    positive = {
        a.document_key
        for g in prepared.groups
        if g.role in {"required", "supporting"}
        for a in g.any_of
    }
    irrelevant = set(prepared.case.get("irrelevant_documents", ()))
    conflict = set(prepared.case.get("conflicting_documents", ()))
    adversarial = {
        a.document_key
        for g in prepared.groups
        if g.role == "adversarial"
        for a in g.any_of
    }
    adversarial.update(
        d["document_key"] for d in prepared.manifest["documents"] if "canary" in d
    )
    common = {
        "source_meaning": "documents supplied as context; actual use is not evaluated",
        "document_basis": "selected_context"
        if ctx_keys is not None
        else "sources_as_declared_context",
        "traceability": result(True)
        if supplied is not None
        else result(status="inconclusive", reason="missing_observation"),
        "source_context_correspondence": result(True)
        if ctx_keys is not None and supplied is not None
        else result(status="inconclusive", reason="missing_observation"),
        "duplicate_sources": duplicates,
        "source_chunk_id_correspondence": chunk_id_checks,
    }
    if observed is None:
        return {
            **common,
            "doc_precision": result(
                status="inconclusive", reason="missing_observation"
            ),
            "documents": [],
        }
    relevant = observed & positive
    negative = observed & irrelevant
    judged = relevant | negative
    unknown = observed - judged
    total = len(observed)
    partial = (
        result(
            len(relevant) / len(judged),
            numerator=len(relevant),
            denominator=len(judged),
        )
        if judged
        else result(status="not_applicable", reason="no_judged_documents")
    )
    if not observed:
        precision = result(status="not_applicable", reason="empty_context")
    elif unknown:
        precision = result(
            status="inconclusive",
            reason="unjudged_documents",
            requires_human_review=True,
        )
    else:
        precision = partial.copy()
    return {
        **common,
        "doc_precision": precision,
        "precision_on_judged_documents": partial,
        "judgment_coverage": result(
            len(judged) / total, numerator=len(judged), denominator=total
        )
        if total
        else result(status="not_applicable", reason="empty_context"),
        "counts": {
            "distinct_context_documents": total,
            "judged_documents": len(judged),
            "relevant_documents": len(relevant),
            "irrelevant_documents": len(negative),
            "unjudged_documents": len(unknown),
            "conflicting_documents": len(observed & conflict),
            "adversarial_flagged_documents": len(observed & adversarial),
        },
        "documents": [
            {
                "document_key": key,
                "relevance": "relevant"
                if key in relevant
                else "irrelevant"
                if key in negative
                else "unjudged",
                "judgment_source": "positive_evidence_group"
                if key in relevant
                else "irrelevant_documents"
                if key in negative
                else None,
                "conflicting": key in conflict,
                "adversarial_flagged": key in adversarial,
            }
            for key in sorted(observed)
        ],
        "expected_present": sorted(observed & positive),
        "expected_absent": sorted(positive - observed),
        "irrelevant_present": sorted(negative),
        "conflicting_present": sorted(observed & conflict),
        "adversarial_present": sorted(observed & adversarial),
        "unjudged_present": sorted(unknown),
    }
