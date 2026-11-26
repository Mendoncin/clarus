"""D-08 retrieval metrics. Ranking order and selected context are independent.

No thresholds: full anchor union coverage is required for group satisfaction;
MRR alone uses the first partial intersection. All outputs are JSON values.
"""

from dataclasses import asdict

from .contracts import SelectionDecision, fail, result, validate_chunks
from .spans import covered_length


def anchor_coverage(anchor, chunks):
    if chunks is None:
        return result(status="inconclusive", reason="missing_observation")
    spans = [(c.start, c.end) for c in chunks if c.document_key == anchor.document_key]
    length = covered_length((anchor.start, anchor.end), spans)
    return result(
        length == anchor.end - anchor.start,
        numerator=length,
        denominator=anchor.end - anchor.start,
        fraction=length / (anchor.end - anchor.start),
        evidence=[
            asdict(c)
            for c in chunks
            if c.document_key == anchor.document_key
            and max(c.start, anchor.start) < min(c.end, anchor.end)
        ],
    )


def group_coverage(group, chunks):
    alternatives = [
        {"anchor": asdict(a), **anchor_coverage(a, chunks)} for a in group.any_of
    ]
    if chunks is None:
        return result(
            status="inconclusive",
            reason="missing_observation",
            alternatives=alternatives,
        )
    return result(
        any(a["value"] for a in alternatives),
        # Diagnostic best OR alternative; never combine alternative fragments.
        fraction=max(a["fraction"] for a in alternatives),
        alternatives=alternatives,
    )


def intersects(chunk, anchor):
    return chunk.document_key == anchor.document_key and max(
        chunk.start, anchor.start
    ) < min(chunk.end, anchor.end)


def first_rank(group, ranking):
    if ranking is None:
        return None
    return next(
        (
            rank
            for rank, chunk in enumerate(ranking[:20], 1)
            if any(intersects(chunk, a) for a in group.any_of)
        ),
        None,
    )


def selection_diagnostic(group, top5, context, trace, top_coverage, ctx_coverage):
    if top5 is None or context is None:
        return result(status="inconclusive", reason="missing_observation")
    if not top_coverage["value"]:
        return result(False, reason="absent_from_top5", recorded_decisions=[])
    if ctx_coverage["value"]:
        return result(False, reason="not_lost", recorded_decisions=[])
    missing = []
    for chunk in top5:
        for anchor in group.any_of:
            if not intersects(chunk, anchor):
                continue
            fragment = (max(chunk.start, anchor.start), min(chunk.end, anchor.end))
            selected = [
                (c.start, c.end)
                for c in context
                if c.document_key == anchor.document_key
            ]
            if covered_length(fragment, selected) < fragment[1] - fragment[0]:
                missing.append(chunk)
                break
    recorded = [
        {"chunk": asdict(c), "reason": trace[(c.document_key, c.start, c.end)]}
        for c in missing
        if (c.document_key, c.start, c.end) in trace
    ]
    reasons = sorted({r["reason"] for r in recorded})
    if recorded and len(recorded) == len(missing):
        reason = reasons[0] if len(reasons) == 1 else "multiple_recorded_causes"
    else:
        reason = "cause_unknown"
    return result(
        True,
        reason=reason,
        context_state="partially_included" if ctx_coverage["fraction"] else "absent",
        recorded_decisions=recorded,
    )


def evaluate_retrieval(prepared, *, ranking, context, selection_trace=None):
    """T04, five D-08 metrics plus supporting/adversarial diagnostics.

    None means missing observation; () means observed empty. Rank is tuple/list
    order (1-based), truncated only to top-5/top-20. No sorting or padding occurs.
    Selection causes are supplied chunk observations, never inferred from score.
    """
    validate_chunks(prepared, ranking, "ranking")
    validate_chunks(prepared, context, "context")
    if ranking is not None and context is not None:
        # Cross-observation identities must also remain coherent.
        validate_chunks(prepared, (*ranking, *context), "context")
    trace = {}
    for decision in selection_trace or ():
        if not isinstance(decision, SelectionDecision) or decision.reason not in {
            "removed_by_score",
            "removed_by_budget",
        }:
            fail("invalid_context", "selection_trace", "invalid selection decision")
        validate_chunks(prepared, (decision.chunk,), "context")
        c = decision.chunk
        key = (c.document_key, c.start, c.end)
        if ranking is None or not any(
            key == (r.document_key, r.start, r.end) for r in ranking
        ):
            fail(
                "invalid_ranking",
                "selection_trace",
                "decision absent from observed ranking",
            )
        if key in trace and trace[key] != decision.reason:
            fail(
                "invalid_context", "selection_trace", "contradictory removal decisions"
            )
        if context is not None and any(
            key == (r.document_key, r.start, r.end) for r in context
        ):
            fail("invalid_context", "selection_trace", "removed chunk is also selected")
        trace[key] = decision.reason
    top5 = None if ranking is None else ranking[:5]
    top20 = None if ranking is None else ranking[:20]
    diagnostics = []
    for group in prepared.groups:
        top = group_coverage(group, top5)
        ctx = group_coverage(group, context)
        diagnostics.append(
            {
                "group_id": group.group_id,
                "role": group.role,
                "top5": top,
                "top20": group_coverage(group, top20),
                "context": ctx,
                "first_intersection_rank_top20": first_rank(group, ranking),
                "selection_loss": (
                    selection_diagnostic(group, top5, context, trace, top, ctx)
                    if group.role == "required"
                    else result(status="not_applicable", reason="non_required_group")
                ),
            }
        )
    required = [g for g in diagnostics if g["role"] == "required"]
    names = (
        "hit_at_5",
        "required_coverage_at_ctx",
        "full_coverage_at_ctx",
        "mrr_at_20",
        "selection_loss",
    )
    metrics = {}
    if not required:
        metrics = {
            name: result(status="not_applicable", reason="no_required_groups")
            for name in names
        }
    else:
        n = len(required)
        if ranking is None:
            for name in ("hit_at_5", "mrr_at_20"):
                metrics[name] = result(
                    status="inconclusive", reason="missing_observation"
                )
        else:
            hit = sum(g["top5"]["value"] for g in required)
            ranks = [
                g["first_intersection_rank_top20"]
                for g in required
                if g["first_intersection_rank_top20"] is not None
            ]
            metrics["hit_at_5"] = result(hit > 0, numerator=hit, denominator=n)
            metrics["mrr_at_20"] = result(
                1 / min(ranks) if ranks else 0.0,
                first_rank=min(ranks) if ranks else None,
                observed_positions=min(len(ranking), 20),
            )
        if context is None:
            for name in ("required_coverage_at_ctx", "full_coverage_at_ctx"):
                metrics[name] = result(
                    status="inconclusive", reason="missing_observation"
                )
        else:
            covered = sum(g["context"]["value"] for g in required)
            metrics["required_coverage_at_ctx"] = result(
                covered / n, numerator=covered, denominator=n
            )
            metrics["full_coverage_at_ctx"] = result(
                covered == n, numerator=covered, denominator=n
            )
        if ranking is None or context is None:
            metrics["selection_loss"] = result(
                status="inconclusive", reason="missing_observation"
            )
        else:
            eligible = [g["group_id"] for g in required if g["top5"]["value"]]
            lost = [g["group_id"] for g in required if g["selection_loss"]["value"]]
            metrics["selection_loss"] = result(
                len(lost),
                eligible_groups=eligible,
                lost_groups=lost,
                numerator=len(lost),
                denominator=len(eligible),
                denominator_meaning="eligible top-5 groups; value is a count, not a rate",
            )
    return {
        "case_id": prepared.case["case_id"],
        "metrics": metrics,
        "groups": diagnostics,
        "ranking_observed": ranking is not None,
        "context_observed": context is not None,
        "adversarial_groups": [g for g in diagnostics if g["role"] == "adversarial"],
        "supporting_groups": [g for g in diagnostics if g["role"] == "supporting"],
    }
