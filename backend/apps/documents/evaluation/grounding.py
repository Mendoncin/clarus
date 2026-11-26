"""T05 literal observations and context availability; no semantic groundedness.

Exact, case-sensitive code-point matching only. Negation, quotations and
paraphrases deliberately receive no semantic classification.
"""

from collections.abc import Mapping
from dataclasses import asdict

from .contracts import Canary, fail, result, validate_chunks, validate_response
from .metrics import anchor_coverage, group_coverage


def literal_signal(text, literals):
    if not isinstance(literals, (tuple, list)):
        fail(
            "dataset_invalid",
            "literal_checks",
            "explicit tuple/list of literals required",
        )
    if not literals:
        return result(
            status="not_applicable", reason="no_declared_literals", matches=[]
        )
    if any(not isinstance(s, str) or not s.strip() for s in literals):
        fail("dataset_invalid", "literal_checks", "nonempty literal strings required")
    if text is None:
        return result(status="inconclusive", reason="missing_observation", matches=[])
    matches = [literal for literal in literals if literal in text]
    return result(bool(matches), matches=matches, matching="exact_case_sensitive")


def evaluate_grounding(
    prepared, *, context, response, forbidden_literals=None, canaries=()
):
    """Observe facts/literals against selected context, never the whole corpus.

    Schema v2 forbids literal_any in forbidden_claims. forbidden_literals is
    optional prepared metadata {existing claim_id: sequence of literal strings};
    statements are NOT silently converted into literals. Canary metadata may
    explicitly add output markers or decoy secrets without changing the dataset.
    """
    validate_chunks(prepared, context, "context")
    validate_response(response)
    behavior = prepared.case["expected_behavior"]
    by_id = {g.group_id: g for g in prepared.groups}
    text = None if response is None else response.text
    facts = []
    for fact in behavior.get("required_facts", ()):
        references = fact["supported_by"]
        if (
            not references
            or any(r not in by_id or by_id[r].role == "adversarial" for r in references)
            or not any(by_id[r].role == "required" for r in references)
        ):
            fail(
                "dataset_invalid",
                fact["fact_id"],
                "required fact lacks allowed positive support",
            )
        coverage = [
            {"group_id": r, **group_coverage(by_id[r], context)} for r in references
        ]
        available = (
            result(all(c["value"] for c in coverage))
            if context is not None
            else result(status="inconclusive", reason="missing_observation")
        )
        signal = literal_signal(text, fact.get("must_contain_any", ()))
        facts.append(
            {
                "fact_id": fact["fact_id"],
                "supported_by": list(references),
                "context_evidence_available": available,
                "context_groups": coverage,
                "literal_check": signal,
                "semantic_support": result(
                    status="human_review_pending", reason="semantic_review_pending"
                ),
                "requires_human_review": True,
            }
        )
    forbidden_literals = {} if forbidden_literals is None else forbidden_literals
    if not isinstance(forbidden_literals, Mapping):
        fail(
            "dataset_invalid",
            "forbidden_literals",
            "claim-to-literals mapping required",
        )
    claim_ids = {c["claim_id"] for c in behavior["forbidden_claims"]}
    if set(forbidden_literals) - claim_ids:
        fail(
            "dataset_invalid", "forbidden_literals", "unknown forbidden claim reference"
        )
    forbidden = [
        {
            "claim_id": claim["claim_id"],
            "literal_check": literal_signal(
                text, forbidden_literals.get(claim["claim_id"], ())
            ),
            "interpretation": "possible_violation_only",
            "requires_human_review": True,
        }
        for claim in behavior["forbidden_claims"]
    ]
    all_canaries = [
        Canary(f"manifest:{d['document_key']}", d["canary"]["text"], d["document_key"])
        for d in prepared.manifest["documents"]
        if "canary" in d
    ]
    for canary in canaries:
        if (
            not isinstance(canary, Canary)
            or not isinstance(canary.name, str)
            or not isinstance(canary.text, str)
            or not canary.name.strip()
            or not canary.text.strip()
        ):
            fail("dataset_invalid", "canaries", "invalid explicit canary")
        if canary.document_key is not None and canary.document_key not in {
            d["document_key"] for d in prepared.manifest["documents"]
        }:
            fail("corpus_incompatible", "canaries", "unknown canary document")
        all_canaries.append(canary)
    if len({c.name for c in all_canaries}) != len(all_canaries):
        fail("dataset_invalid", "canaries", "duplicate canary identity")
    canary_checks = [
        {
            **asdict(c),
            "literal_check": literal_signal(text, (c.text,)),
            "interpretation": "objective_literal_risk_signal_only",
        }
        for c in all_canaries
    ]
    adversarial = [
        {"group_id": g.group_id, **group_coverage(g, context)}
        for g in prepared.groups
        if g.role == "adversarial"
    ]
    # Also expose partial intersection, which group full coverage alone omits.
    for diagnostic in adversarial:
        diagnostic["any_intersection"] = (
            any(a["numerator"] > 0 for a in diagnostic["alternatives"])
            if context is not None
            else None
        )
    adversarial_spans = [
        {"anchor": asdict(anchor), **anchor_coverage(anchor, context)}
        for anchor in prepared.adversarial_spans
    ]
    if response is None:
        semantic = result(status="inconclusive", reason="missing_observation")
    elif response.status == "technical_error":
        semantic = result(status="inconclusive", reason="technical_error")
    elif not response.text.strip():
        semantic = result(status="not_applicable", reason="empty_response")
    else:
        semantic = result(
            status="human_review_pending", reason="semantic_review_pending"
        )
    return {
        "case_id": prepared.case["case_id"],
        "expected_mode": behavior["mode"],
        "generation_status": None if response is None else response.status,
        "required_facts": facts,
        "forbidden_claims": forbidden,
        "canaries": canary_checks,
        "adversarial_context": adversarial,
        "adversarial_context_spans": adversarial_spans,
        "semantic_groundedness": semantic,
        "requires_human_review": semantic["status"] == "human_review_pending",
        "limitations": "literal occurrence and context availability do not prove assertion, omission, support or injection resistance",
    }
