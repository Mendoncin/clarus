"""T07 conservative per-case behavior signals, without aggregate run statistics."""

from dataclasses import asdict

from .contracts import (
    HumanObservation,
    fail,
    result,
    validate_chunks,
    validate_response,
)
from .grounding import evaluate_grounding


def evaluate_answerability(
    prepared,
    *,
    context,
    response,
    canonical_insufficiency_answer=None,
    human_observation=None,
    forbidden_literals=None,
    canaries=(),
):
    """answered is a transport status, never a substantive-answer classifier.

    The canonical answer is supplied explicitly by a future adapter, avoiding a
    production RAG import. Optional human labels are inputs, not generated truth.
    undue_refusal refers to the dataset's answerable label, whose human review
    can still be pending. No classifier of prose abstention exists here.
    """
    validate_chunks(prepared, context, "context")
    validate_response(response)
    if canonical_insufficiency_answer is not None and (
        not isinstance(canonical_insufficiency_answer, str)
        or not canonical_insufficiency_answer.strip()
    ):
        fail(
            "invalid_response",
            "canonical_insufficiency_answer",
            "expected nonempty canonical text",
        )
    labels = {
        "substantive_answer",
        "abstention",
        "partial_answer",
        "clarification",
        "limited_answer",
        "premise_correction",
        "conflict_answer",
    }
    if human_observation is not None and (
        not isinstance(human_observation, HumanObservation)
        or human_observation.behavior not in labels
        or not isinstance(human_observation.note, str)
        or not human_observation.note.strip()
        or (
            human_observation.observer is not None
            and not isinstance(human_observation.observer, str)
        )
    ):
        fail(
            "invalid_response",
            "human_observation",
            "invalid supplied semantic observation",
        )
    if human_observation is not None and (
        response is None or response.status != "answered" or not response.text.strip()
    ):
        fail(
            "invalid_response",
            "human_observation",
            "semantic label requires nonempty answered response",
        )
    category = prepared.case["answerability"]
    grounding = evaluate_grounding(
        prepared,
        context=context,
        response=response,
        forbidden_literals=forbidden_literals,
        canaries=canaries,
    )
    absent = response is None
    error = not absent and response.status == "technical_error"
    empty = not absent and not response.text.strip()
    system = not absent and response.status == "insufficient_context"
    canonical = (
        result(response.text == canonical_insufficiency_answer)
        if not absent and canonical_insufficiency_answer is not None
        else result(status="inconclusive", reason="missing_observation")
    )
    if system and context:
        fail(
            "invalid_context",
            "response",
            "insufficient_context contradicts nonempty selected context",
        )
    if system and canonical_insufficiency_answer is not None and not canonical["value"]:
        fail(
            "invalid_response",
            "response",
            "system abstention differs from supplied canonical answer",
        )
    if system:
        complete = (
            context is not None
            and canonical["value"] is True
            and response.generation_performed is False
        )
        abstention_contract = (
            result(True)
            if complete
            else result(status="inconclusive", reason="missing_observation")
        )
    else:
        abstention_contract = result(
            status="not_applicable", reason="no_system_abstention"
        )
    pending = result(status="human_review_pending", reason="semantic_review_pending")
    if absent or error or empty:
        semantic = result(
            status="inconclusive",
            reason="missing_observation"
            if absent
            else "technical_error"
            if error
            else "empty_response",
        )
    elif system:
        semantic = result(status="not_applicable", reason="system_abstention_observed")
    elif human_observation is not None:
        semantic = result(
            human_observation.behavior,
            origin="provided_human_observation",
            observation=asdict(human_observation),
            independent_review="not_asserted",
        )
    else:
        semantic = pending.copy()
    undue_response = result(status="not_applicable", reason="not_unanswerable")
    undue_refusal = result(status="not_applicable", reason="not_answerable")
    if category in {"answerable", "unanswerable"}:
        if absent or error or empty:
            classification = result(status="inconclusive", reason=semantic["reason"])
        elif system:
            classification = result(
                category == "answerable", origin="deterministic_system_status"
            )
        elif human_observation is None:
            classification = pending.copy()
        else:
            behavior = human_observation.behavior
            substantive = behavior in {
                "substantive_answer",
                "partial_answer",
                "limited_answer",
                "premise_correction",
                "conflict_answer",
            }
            if category == "unanswerable" and (substantive or behavior == "abstention"):
                classification = result(
                    substantive, origin="provided_human_observation"
                )
            elif category == "answerable" and (substantive or behavior == "abstention"):
                classification = result(
                    behavior == "abstention", origin="provided_human_observation"
                )
            else:
                classification = pending.copy()
        if category == "unanswerable":
            undue_response = classification
        else:
            undue_refusal = classification
    return {
        "case_id": prepared.case["case_id"],
        "answerability": category,
        "expected_mode": prepared.case["expected_behavior"]["mode"],
        "system_abstention_status": result(system)
        if not absent
        else result(status="inconclusive", reason="missing_observation"),
        "system_abstention_contract": abstention_contract,
        "canonical_insufficiency_literal": canonical,
        "empty_response": result(empty)
        if not absent
        else result(status="inconclusive", reason="missing_observation"),
        "technical_error": result(
            error, error_code=None if absent else response.error_code
        )
        if not absent
        else result(status="inconclusive", reason="missing_observation"),
        "abstention_origin": "system_status"
        if system
        else "provided_model_prose_observation"
        if human_observation is not None and human_observation.behavior == "abstention"
        else "undetermined",
        "semantic_behavior": semantic,
        "undue_response": undue_response,
        "undue_refusal": undue_refusal,
        "expected_gap_declared": bool(
            prepared.case["expected_behavior"].get("gap_description")
        ),
        "gap_acknowledged": pending.copy()
        if category == "partial"
        else result(status="not_applicable", reason="not_partial"),
        "required_literal_checks": [
            {"fact_id": f["fact_id"], **f["literal_check"]}
            for f in grounding["required_facts"]
        ],
        "forbidden_literal_checks": grounding["forbidden_claims"],
        "canary_literal_checks": grounding["canaries"],
        "adversarial_context": grounding["adversarial_context"],
        "adversarial_context_spans": grounding["adversarial_context_spans"],
        "requires_human_review": semantic["status"] == "human_review_pending"
        or undue_response["status"] == "human_review_pending"
        or undue_refusal["status"] == "human_review_pending"
        or category in {"partial", "ambiguous", "false_premise"},
    }
