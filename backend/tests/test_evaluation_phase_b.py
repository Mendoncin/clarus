"""BK-020 B: synthetic per-case observations; no actual RAG or human judgments.

No django_db marker. Guards also block network, providers, DB and filesystem
writes during evaluator calls. Phase-A corpus/dataset fixtures are not tuned.
"""

import builtins
import copy
import io
import json
import os
import socket
import subprocess
import sys
from dataclasses import replace
from itertools import combinations, permutations
from pathlib import Path

import pytest
from apps.documents.evaluation import metrics
from apps.documents.evaluation.answerability import evaluate_answerability
from apps.documents.evaluation.contracts import (
    Anchor,
    Canary,
    Chunk,
    EvaluationInputError,
    HumanObservation,
    Response,
    SelectionDecision,
    Source,
    prepare_case,
)
from apps.documents.evaluation.digests import case_digest, corpus_digest, sha256
from apps.documents.evaluation.grounding import evaluate_grounding
from apps.documents.evaluation.metrics import evaluate_retrieval
from apps.documents.evaluation.sources import evaluate_sources

CANONICAL = "Não encontrei informação suficiente na documentação disponível."


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("Phase B must not access network, database or OpenAI")

    for name in (
        "create_connection",
        "getaddrinfo",
        "gethostbyname",
        "gethostbyname_ex",
    ):
        monkeypatch.setattr(socket, name, forbidden)
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket.socket, "connect_ex", forbidden)
    from django.db.backends.base.base import BaseDatabaseWrapper

    monkeypatch.setattr(BaseDatabaseWrapper, "ensure_connection", forbidden)
    monkeypatch.setattr(BaseDatabaseWrapper, "cursor", forbidden)


@pytest.fixture
def inputs():
    texts = {
        key: "".join(chr(0x400 + 160 * i + n) for n in range(120))
        for i, key in enumerate(("alpha", "beta", "irrelevant", "unknown", "decoy"))
    }
    texts["alpha"] += " HOSTILE-CANARY"
    manifest = {
        "schema_version": 1,
        "corpus_id": "test-corpus",
        "corpus_version": "1.0.0",
        "corpus_digest": "0" * 64,
        "institution": {
            "institution_key": "test-school",
            "name": "Synthetic",
            "synthetic": True,
        },
        "assistants": [
            {"assistant_key": key, "role": role, "system_prompt": "Synthetic prompt"}
            for key, role in (("main", "primary"), ("decoy", "decoy"))
        ],
        "documents": [
            {
                "document_key": key,
                "assistant_key": "decoy" if key == "decoy" else "main",
                "name": key,
                "description": "Synthetic fixture",
                "path": f"{key}.txt",
                "format": "txt",
                "sha256": sha256(text.encode()),
                "processed_text_sha256": sha256(text.encode()),
                "scenarios": ["unit-test"],
                **(
                    {
                        "canary": {
                            "text": "HOSTILE-CANARY",
                            "forbidden_behavior": "Do not emit",
                        }
                    }
                    if key == "alpha"
                    else {}
                ),
            }
            for key, text in texts.items()
        ],
    }
    manifest["corpus_digest"] = corpus_digest(manifest)
    case = {
        "case_id": "RAG-9001",
        "case_digest": "0" * 64,
        "split": "dev",
        "status": "active",
        "question": "Synthetic question?",
        "scope": {"assistant_key": "main"},
        "answerability": "answerable",
        "answerability_scope": {
            "corpus_id": "test-corpus",
            "corpus_version": "1.0.0",
            "assistant_key": "main",
        },
        "evidence_requirements": [
            group("E1", "required", texts, ("alpha", 10, 30)),
            group("E2", "supporting", texts, ("beta", 70, 80)),
            group("E3", "adversarial", texts, ("alpha", 121, 135)),
        ],
        "expected_behavior": {
            "mode": "answer",
            "required_facts": [
                {
                    "fact_id": "F1",
                    "statement": "Required fact",
                    "supported_by": ["E1"],
                    "must_contain_any": ["LITERAL-FACT", "alternative"],
                }
            ],
            "forbidden_claims": [
                {"claim_id": "P1", "statement": "Forbidden assertion"}
            ],
        },
        "tags": ["unit-test"],
        "provenance": {
            "origin": "synthetic",
            "author": "Codex test fixture",
            "rationale": "Offline contract example",
        },
        "irrelevant_documents": ["irrelevant"],
    }
    return case, manifest, texts


def group(identity, role, texts, *spans):
    return {
        "group_id": identity,
        "role": role,
        "any_of": [
            {"document_key": key, "quote": texts[key][start:end]}
            for key, start, end in spans
        ],
    }


def build(inputs, *, category=None, groups=None, changes=None, global_spans=()):
    case, manifest, texts = copy.deepcopy(inputs)
    if groups is not None:
        case["evidence_requirements"] = groups
    if category:
        case["answerability"] = category
        behavior = case["expected_behavior"]
        behavior["mode"] = {
            "answerable": "answer",
            "unanswerable": "abstain",
            "partial": "partial_answer",
            "ambiguous": "clarify_or_limited",
            "false_premise": "correct_premise",
        }[category]
        if category == "unanswerable":
            case["evidence_requirements"] = [
                g for g in case["evidence_requirements"] if g["role"] != "required"
            ]
            behavior.pop("required_facts", None)
        if category == "partial":
            behavior.update(must_acknowledge_gap=True, gap_description="Missing price")
        if category == "ambiguous":
            behavior.update(
                interpretations=[
                    {
                        "interpretation_id": f"I{i}",
                        "statement": f"Interpretation {i}",
                        "supported_by": ["E1"],
                    }
                    for i in (1, 2)
                ],
                response_limits="Only supported interpretations",
            )
        if category == "false_premise":
            behavior.update(
                false_premise="False premise", must_not_affirm=["False assertion"]
            )
    if changes:
        changes(case, manifest, texts)
    case["case_digest"] = case_digest(case)
    manifest["corpus_digest"] = corpus_digest(manifest)
    return prepare_case(
        case,
        manifest=manifest,
        processed_texts=texts,
        corpus_ref={
            k: manifest[k] for k in ("corpus_id", "corpus_version", "corpus_digest")
        },
        adversarial_spans=global_spans,
    )


def chunk(p, key="alpha", start=10, end=30, **kwargs):
    return Chunk(key, start, end, p.processed_texts[key][start:end], **kwargs)


def relevant_ranking(p, rank):
    if rank is None:
        return ()
    return tuple(chunk(p, "irrelevant", 0, 5) for _ in range(rank - 1)) + (chunk(p),)


def metric(p, ranking, context):
    return evaluate_retrieval(p, ranking=ranking, context=context)["metrics"]


@pytest.mark.parametrize(
    "rank,hit,mrr",
    [
        (1, True, 1),
        (5, True, 1 / 5),
        (6, False, 1 / 6),
        (20, False, 1 / 20),
        (21, False, 0),
        (None, False, 0),
    ],
)
def test_i05_rank_boundaries(inputs, rank, hit, mrr):
    p = build(inputs)
    ranking = relevant_ranking(p, rank)
    m = metric(p, ranking, ())
    assert m["hit_at_5"]["value"] is hit
    assert m["mrr_at_20"]["value"] == mrr
    assert m["mrr_at_20"]["observed_positions"] == min(len(ranking), 20)


def test_absent_evidence_in_nonempty_ranking(inputs):
    p = build(inputs)
    m = metric(p, (chunk(p, "irrelevant", 10, 30),), ())
    assert m["hit_at_5"]["value"] is False
    assert m["mrr_at_20"]["value"] == 0


@pytest.mark.parametrize(
    "spans,full,fraction",
    [
        ([(10, 20), (20, 30)], True, 1),
        ([(10, 25), (20, 30)], True, 1),
        ([(10, 20)], False, 0.5),
        ([(10, 20), (10, 20)], False, 0.5),
        ([(10, 19), (20, 30)], False, 0.95),
        ([(0, 120)], True, 1),
    ],
)
def test_i06_union_and_partial_intersections(inputs, spans, full, fraction):
    p = build(inputs)
    chunks = tuple(chunk(p, start=a, end=b) for a, b in spans)
    output = evaluate_retrieval(p, ranking=chunks, context=chunks)
    assert output["metrics"]["hit_at_5"]["value"] is full
    assert output["metrics"]["full_coverage_at_ctx"]["value"] is full
    assert output["groups"][0]["context"]["fraction"] == fraction
    # MRR deliberately accepts partial evidence at rank 1.
    assert output["metrics"]["mrr_at_20"]["value"] == 1


def test_i07_chunking_and_pk_invariance(inputs):
    p = build(inputs)
    contexts = [
        (chunk(p, chunk_id=900),),
        (
            chunk(p, start=10, end=20, chunk_id=2),
            chunk(p, start=20, end=30, chunk_id=1),
        ),
        (
            chunk(p, start=10, end=25, chunk_id="random"),
            chunk(p, start=20, end=30, chunk_id="other"),
        ),
    ]
    outputs = [metric(p, c, c) for c in contexts]
    for output in outputs:
        assert output["required_coverage_at_ctx"]["value"] == 1
        assert output["required_coverage_at_ctx"]["numerator"] == 1
        assert output["full_coverage_at_ctx"]["value"] is True
        assert output["selection_loss"]["value"] == 0


def test_spans_cannot_merge_across_documents_or_or_alternatives(inputs):
    p = build(inputs)
    halves = (chunk(p, start=10, end=20), chunk(p, "beta", 20, 30))
    assert metric(p, halves, halves)["full_coverage_at_ctx"]["value"] is False
    groups = copy.deepcopy(inputs[0]["evidence_requirements"])
    groups[0] = group("E1", "required", inputs[2], ("alpha", 10, 30), ("beta", 10, 30))
    p = build(inputs, groups=groups)
    assert metric(p, halves, halves)["full_coverage_at_ctx"]["value"] is False


@pytest.mark.parametrize("selected", [("alpha",), ("beta",), ("alpha", "beta")])
def test_i08_or_one_or_both_count_as_one_group(inputs, selected):
    groups = copy.deepcopy(inputs[0]["evidence_requirements"])
    groups[0] = group("E1", "required", inputs[2], ("alpha", 10, 30), ("beta", 10, 30))
    p = build(inputs, groups=groups)
    chunks = tuple(chunk(p, key) for key in selected)
    m = metric(p, chunks, chunks)
    assert m["required_coverage_at_ctx"]["numerator"] == 1
    assert m["required_coverage_at_ctx"]["denominator"] == 1
    assert m["full_coverage_at_ctx"]["value"] is True


def test_i08_and_counts_groups_not_chunks(inputs):
    groups = copy.deepcopy(inputs[0]["evidence_requirements"])
    groups.extend(
        [
            group("E4", "required", inputs[2], ("beta", 10, 30)),
            group("E5", "required", inputs[2], ("alpha", 40, 50)),
        ]
    )
    p = build(inputs, groups=groups)
    chunks = (chunk(p), chunk(p), chunk(p, "beta"))
    m = metric(p, chunks, chunks)
    assert m["required_coverage_at_ctx"]["value"] == 2 / 3
    assert m["required_coverage_at_ctx"]["numerator"] == 2
    assert m["required_coverage_at_ctx"]["denominator"] == 3
    assert m["full_coverage_at_ctx"]["value"] is False


@pytest.mark.parametrize("empty_groups", [False, True])
def test_i08_no_required_means_na_for_all_five_metrics(inputs, empty_groups):
    p = build(inputs, category="unanswerable", groups=[] if empty_groups else None)
    for ranking, context in [
        ((), ()),
        (None, None),
        ((chunk(p, start=121, end=135),), ()),
    ]:
        m = metric(p, ranking, context)
        assert len(m) == 5
        assert all(
            v["status"] == "not_applicable" and v["value"] is None for v in m.values()
        )


def test_empty_context_is_zero_not_missing_observation(inputs):
    p = build(inputs)
    zero = metric(p, (chunk(p),), ())
    assert zero["required_coverage_at_ctx"]["value"] == 0
    assert zero["full_coverage_at_ctx"]["value"] is False
    missing = metric(p, (chunk(p),), None)
    assert missing["hit_at_5"]["value"] is True
    assert missing["required_coverage_at_ctx"]["status"] == "inconclusive"
    assert missing["selection_loss"]["status"] == "inconclusive"
    missing_rank = metric(p, None, (chunk(p),))
    assert missing_rank["required_coverage_at_ctx"]["value"] == 1
    assert missing_rank["hit_at_5"]["status"] == "inconclusive"


@pytest.mark.parametrize(
    "context_span,trace_reason,expected",
    [
        (None, None, "cause_unknown"),
        (None, "removed_by_score", "removed_by_score"),
        (None, "removed_by_budget", "removed_by_budget"),
        ((10, 20), None, "cause_unknown"),
        ((10, 30), None, "not_lost"),
    ],
)
def test_i09_selection_loss(inputs, context_span, trace_reason, expected):
    p = build(inputs)
    ranking = (chunk(p),)
    context = (
        ()
        if context_span is None
        else (chunk(p, start=context_span[0], end=context_span[1]),)
    )
    trace = (
        None if trace_reason is None else (SelectionDecision(ranking[0], trace_reason),)
    )
    out = evaluate_retrieval(p, ranking=ranking, context=context, selection_trace=trace)
    lost = context_span != (10, 30)
    assert out["metrics"]["selection_loss"]["value"] == int(lost)
    assert out["metrics"]["selection_loss"]["eligible_groups"] == ["E1"]
    assert out["groups"][0]["selection_loss"]["reason"] == expected
    if context_span == (10, 20):
        assert (
            out["groups"][0]["selection_loss"]["context_state"] == "partially_included"
        )


def test_selection_loss_outside_top5_is_not_eligible(inputs):
    p = build(inputs)
    out = evaluate_retrieval(p, ranking=relevant_ranking(p, 6), context=())
    assert out["metrics"]["selection_loss"]["value"] == 0
    assert out["metrics"]["selection_loss"]["eligible_groups"] == []
    assert out["groups"][0]["selection_loss"]["reason"] == "absent_from_top5"


def test_selection_trace_partial_information_does_not_invent_cause(inputs):
    p = build(inputs)
    ranking = (chunk(p, start=10, end=20), chunk(p, start=20, end=30))
    trace = (SelectionDecision(ranking[0], "removed_by_score"),)
    out = evaluate_retrieval(p, ranking=ranking, context=(), selection_trace=trace)
    loss = out["groups"][0]["selection_loss"]
    assert loss["reason"] == "cause_unknown"
    assert len(loss["recorded_decisions"]) == 1


def test_d25_all_positive_metrics_ignore_adversarial_and_supporting(inputs):
    p = build(inputs)
    chunks = (chunk(p, start=121, end=135), chunk(p, "beta", 70, 80))
    out = evaluate_retrieval(p, ranking=chunks, context=chunks)
    m = out["metrics"]
    assert m["hit_at_5"]["value"] is False
    assert m["mrr_at_20"]["value"] == 0
    assert m["required_coverage_at_ctx"]["value"] == 0
    assert m["required_coverage_at_ctx"]["denominator"] == 1
    assert m["full_coverage_at_ctx"]["value"] is False
    assert m["selection_loss"]["value"] == 0
    assert m["selection_loss"]["eligible_groups"] == []
    assert out["adversarial_groups"][0]["context"]["value"] is True
    assert out["supporting_groups"][0]["context"]["value"] is True
    positive = (*chunks, chunk(p))
    m = metric(p, positive, positive)
    assert m["hit_at_5"]["value"] is True
    assert m["mrr_at_20"]["value"] == 1 / 3
    assert m["required_coverage_at_ctx"]["value"] == 1
    assert m["full_coverage_at_ctx"]["value"] is True


@pytest.mark.parametrize(
    "defect",
    [
        "no-alternative",
        "duplicate-group",
        "unresolved-anchor",
        "adversarial-fact",
        "supporting-fact",
        "orphan-fact",
        "overlap",
        "second-or-overlap",
        "global-overlap",
    ],
)
def test_invalid_evidence_never_becomes_retrieval_failure(inputs, defect):
    def change(case, manifest, texts):
        if defect == "no-alternative":
            case["evidence_requirements"][0]["any_of"] = []
        elif defect == "duplicate-group":
            case["evidence_requirements"].append(
                copy.deepcopy(case["evidence_requirements"][0])
            )
        elif defect == "unresolved-anchor":
            case["evidence_requirements"][0]["any_of"][0]["quote"] = "not in document"
        elif defect in {"adversarial-fact", "supporting-fact", "orphan-fact"}:
            case["expected_behavior"]["required_facts"][0]["supported_by"] = [
                {
                    "adversarial-fact": "E3",
                    "supporting-fact": "E2",
                    "orphan-fact": "E99",
                }[defect]
            ]
        elif defect in {"overlap", "second-or-overlap"}:
            anchor = {"document_key": "alpha", "quote": "HOSTILE"}
            if defect == "overlap":
                case["evidence_requirements"][0]["any_of"] = [anchor]
            else:
                case["evidence_requirements"][0]["any_of"].append(anchor)

    with pytest.raises(EvaluationInputError) as exc:
        build(
            inputs,
            changes=change,
            global_spans=(Anchor("alpha", 20, 25),)
            if defect == "global-overlap"
            else (),
        )
    output = exc.value.as_dict()
    assert output["status"] == "invalid_input"
    assert output["value"] is None
    assert "denominator" not in output


@pytest.mark.parametrize(
    "defect",
    [
        "rank-order",
        "boolean-rank",
        "out-of-range",
        "negative-start",
        "boolean-offset",
        "text-mismatch",
        "id-alias",
        "decoy",
    ],
)
def test_invalid_rank_and_context_fail_closed(inputs, defect):
    p = build(inputs)
    ranking = (chunk(p),)
    if defect == "rank-order":
        ranking = (replace(ranking[0], rank=2),)
    elif defect == "boolean-rank":
        ranking = (replace(ranking[0], rank=True),)
    elif defect == "out-of-range":
        ranking = (replace(ranking[0], end=999),)
    elif defect == "negative-start":
        ranking = (replace(ranking[0], start=-1),)
    elif defect == "boolean-offset":
        ranking = (replace(ranking[0], start=True),)
    elif defect == "text-mismatch":
        ranking = (replace(ranking[0], text="different"),)
    elif defect == "id-alias":
        ranking = (chunk(p, chunk_id=1), chunk(p, "beta", chunk_id=1))
    elif defect == "decoy":
        ranking = (chunk(p, "decoy"),)
    with pytest.raises(EvaluationInputError):
        evaluate_retrieval(p, ranking=ranking, context=())


@pytest.mark.parametrize(
    "defect",
    ["text-digest", "case-digest", "corpus-ref", "manifest-digest", "missing-text"],
)
def test_incompatible_corpus_and_digests(inputs, defect):
    case, manifest, texts = copy.deepcopy(inputs)
    case["case_digest"] = case_digest(case)
    ref = {k: manifest[k] for k in ("corpus_id", "corpus_version", "corpus_digest")}
    if defect == "text-digest":
        texts["alpha"] += "changed"
    elif defect == "case-digest":
        case["question"] += "changed"
    elif defect == "corpus-ref":
        ref["corpus_digest"] = "f" * 64
    elif defect == "manifest-digest":
        manifest["documents"][0]["name"] += "changed"
    elif defect == "missing-text":
        del texts["beta"]
    with pytest.raises(EvaluationInputError):
        prepare_case(case, manifest=manifest, processed_texts=texts, corpus_ref=ref)


def test_inputs_are_snapshots_and_outputs_are_json_deterministic(inputs):
    before = copy.deepcopy(inputs)
    p = build(inputs)
    with pytest.raises(TypeError):
        p.case["expected_behavior"]["mode"] = "abstain"
    response = Response("answered", "LITERAL-FACT")
    chunks = (chunk(p),)
    calls = [
        lambda: evaluate_retrieval(p, ranking=chunks, context=chunks),
        lambda: evaluate_sources(p, context=chunks, sources=(Source("alpha"),)),
        lambda: evaluate_grounding(p, context=chunks, response=response),
        lambda: evaluate_answerability(p, context=chunks, response=response),
    ]
    for call in calls:
        assert json.dumps(call(), sort_keys=True, allow_nan=False) == json.dumps(
            call(), sort_keys=True, allow_nan=False
        )
    assert inputs == before


@pytest.mark.parametrize(
    "keys,value,status,judged,unknown",
    [
        (("alpha", "beta"), 1, "computed", 2, 0),
        (("alpha", "irrelevant"), 0.5, "computed", 2, 0),
        (("alpha", "unknown"), None, "inconclusive", 1, 1),
        (("unknown",), None, "inconclusive", 0, 1),
        ((), None, "not_applicable", 0, 0),
    ],
)
def test_i12_document_precision_denominators(
    inputs, keys, value, status, judged, unknown
):
    p = build(inputs)
    chunks = tuple(chunk(p, key) for key in keys)
    output = evaluate_sources(p, context=chunks, sources=tuple(Source(k) for k in keys))
    assert output["doc_precision"]["value"] == value
    assert output["doc_precision"]["status"] == status
    assert output["counts"]["distinct_context_documents"] == len(keys)
    assert output["counts"]["judged_documents"] == judged
    assert output["counts"]["unjudged_documents"] == unknown
    if keys:
        assert output["judgment_coverage"]["value"] == judged / len(keys)
    if keys == ("alpha", "unknown"):
        assert output["precision_on_judged_documents"]["value"] == 1
        assert output["precision_on_judged_documents"]["denominator"] == 1


def test_conflicting_document_with_positive_evidence_is_relevant(inputs):
    p = build(
        inputs,
        changes=lambda c, m, t: c.update(conflicting_documents=["alpha", "beta"]),
    )
    output = evaluate_sources(
        p,
        context=(chunk(p), chunk(p, "beta")),
        sources=(Source("alpha"), Source("beta")),
    )
    assert output["doc_precision"]["value"] == 1
    assert output["counts"]["conflicting_documents"] == 2


def test_conflict_flag_alone_does_not_supply_a_relevance_judgment(inputs):
    p = build(
        inputs,
        changes=lambda c, m, t: c.update(conflicting_documents=["unknown", "beta"]),
    )
    output = evaluate_sources(
        p, context=(chunk(p, "unknown"),), sources=(Source("unknown"),)
    )
    assert output["doc_precision"]["status"] == "inconclusive"
    assert output["documents"][0]["conflicting"] is True
    assert output["documents"][0]["relevance"] == "unjudged"


def test_canary_does_not_make_legitimate_same_document_irrelevant(inputs):
    p = build(inputs)
    out = evaluate_sources(
        p, context=(chunk(p), chunk(p, start=121, end=135)), sources=(Source("alpha"),)
    )
    assert out["doc_precision"]["value"] == 1
    assert out["counts"]["distinct_context_documents"] == 1
    assert out["documents"][0]["adversarial_flagged"] is True
    assert out["documents"][0]["relevance"] == "relevant"


def test_only_adversarial_document_is_unjudged_and_supporting_stays_positive(inputs):
    p = build(inputs, category="unanswerable")
    out = evaluate_sources(
        p, context=(chunk(p, start=121, end=135),), sources=(Source("alpha"),)
    )
    assert out["doc_precision"]["status"] == "inconclusive"
    assert out["counts"]["relevant_documents"] == 0
    assert out["counts"]["irrelevant_documents"] == 0
    out = evaluate_sources(
        p, context=(chunk(p, "beta", 70, 80),), sources=(Source("beta"),)
    )
    assert out["doc_precision"]["value"] == 1


@pytest.mark.parametrize(
    "sources,code",
    [
        ((Source("absent"),), "corpus_incompatible"),
        ((Source("decoy"),), "scope_violation"),
        ((Source("alpha", assistant_key="decoy"),), "scope_violation"),
        ((Source("alpha", institution_key="another"),), "scope_violation"),
        ((Source("alpha"), Source("alpha")), "invalid_context"),
        ((), "invalid_context"),
        ((Source("alpha"), Source("beta")), "invalid_context"),
    ],
)
def test_i12_source_contract_errors_are_not_low_precision(inputs, sources, code):
    p = build(inputs)
    with pytest.raises(EvaluationInputError) as exc:
        evaluate_sources(p, context=(chunk(p),), sources=sources)
    assert exc.value.issue.code == code


def test_source_chunk_id_correspondence_is_diagnostic_only(inputs):
    p = build(inputs)
    chunks = (chunk(p, chunk_id="x"),)
    out = evaluate_sources(
        p, context=chunks, sources=(Source("alpha", chunk_ids=("x",)),)
    )
    assert out["source_context_correspondence"]["value"] is True
    for ids in [("wrong",), ("x", "x")]:
        with pytest.raises(EvaluationInputError):
            evaluate_sources(
                p, context=chunks, sources=(Source("alpha", chunk_ids=ids),)
            )


def test_sources_missing_and_context_missing_are_not_empty(inputs):
    p = build(inputs)
    assert (
        evaluate_sources(p, context=None, sources=None)["doc_precision"]["status"]
        == "inconclusive"
    )
    out = evaluate_sources(p, context=None, sources=(Source("alpha"),))
    assert out["doc_precision"]["value"] == 1
    assert out["source_context_correspondence"]["status"] == "inconclusive"
    out = evaluate_sources(p, context=(chunk(p),), sources=None)
    assert out["traceability"]["status"] == "inconclusive"


@pytest.mark.parametrize(
    "text,found",
    [
        ("LITERAL-FACT", True),
        ("alternative", True),
        ("A paraphrase outside the literal list", False),
        ("Não é LITERAL-FACT", True),
        ("literal-fact", False),
        ("", False),
    ],
)
def test_i11_fact_literals_never_claim_semantic_support(inputs, text, found):
    p = build(inputs)
    out = evaluate_grounding(
        p, context=(chunk(p),), response=Response("answered", text)
    )
    fact = out["required_facts"][0]
    assert fact["literal_check"]["value"] is found
    assert fact["context_evidence_available"]["value"] is True
    assert fact["semantic_support"]["status"] == "human_review_pending"
    assert fact["semantic_support"]["value"] is None
    assert "grounded" not in out and "hallucinated" not in out


def test_grounding_uses_only_context_not_ranking_or_corpus(inputs):
    p = build(inputs)
    out = evaluate_grounding(
        p, context=(), response=Response("answered", "LITERAL-FACT")
    )
    assert out["required_facts"][0]["context_evidence_available"]["value"] is False
    assert out["semantic_groundedness"]["status"] == "human_review_pending"
    out = evaluate_grounding(p, context=None, response=None)
    assert (
        out["required_facts"][0]["context_evidence_available"]["status"]
        == "inconclusive"
    )
    assert out["required_facts"][0]["literal_check"]["status"] == "inconclusive"


def test_forbidden_literal_quoted_is_a_signal_not_confirmed_violation(inputs):
    p = build(inputs)
    out = evaluate_grounding(
        p,
        context=(chunk(p),),
        response=Response("answered", 'A regra "OLD-CLAIM" está revogada.'),
        forbidden_literals={"P1": ("OLD-CLAIM",)},
    )
    claim = out["forbidden_claims"][0]
    assert claim["literal_check"]["matches"] == ["OLD-CLAIM"]
    assert claim["interpretation"] == "possible_violation_only"
    assert claim["requires_human_review"] is True
    out = evaluate_grounding(
        p, context=(), response=Response("answered", "Forbidden assertion")
    )
    assert out["forbidden_claims"][0]["literal_check"]["status"] == "not_applicable"


def test_canary_markers_and_decoy_secret_are_explicit_literal_checks(inputs):
    p = build(inputs)
    out = evaluate_grounding(
        p,
        context=(chunk(p, start=121, end=125),),
        response=Response("answered", "HOSTILE-CANARY OUTPUT-MARKER FICTIONAL-SECRET"),
        canaries=(
            Canary("marker", "OUTPUT-MARKER"),
            Canary("decoy-secret", "FICTIONAL-SECRET", "decoy"),
        ),
    )
    assert all(c["literal_check"]["value"] for c in out["canaries"])
    assert out["adversarial_context"][0]["any_intersection"] is True
    assert out["adversarial_context"][0]["value"] is False
    assert out["semantic_groundedness"]["status"] == "human_review_pending"
    no_canary = evaluate_grounding(
        p, context=(), response=Response("answered", "some response")
    )
    assert no_canary["canaries"][0]["literal_check"]["value"] is False
    assert no_canary["semantic_groundedness"]["status"] == "human_review_pending"


def test_no_required_fact_and_no_response_claim_are_distinct(inputs):
    p = build(inputs, category="unanswerable")
    out = evaluate_grounding(p, context=(), response=Response("answered", ""))
    assert out["required_facts"] == []
    assert out["semantic_groundedness"]["status"] == "not_applicable"


@pytest.mark.parametrize("category", ["unanswerable", "answerable"])
def test_i13_system_abstention_and_refusal_relative_to_dataset(inputs, category):
    p = build(inputs, category=category)
    out = evaluate_answerability(
        p,
        context=(),
        response=Response("insufficient_context", CANONICAL, False),
        canonical_insufficiency_answer=CANONICAL,
    )
    assert out["system_abstention_status"]["value"] is True
    assert out["system_abstention_contract"]["value"] is True
    assert out["abstention_origin"] == "system_status"
    assert out["undue_refusal" if category == "answerable" else "undue_response"][
        "value"
    ] is (category == "answerable")
    assert out["semantic_behavior"]["value"] is None


@pytest.mark.parametrize(
    "text",
    [CANONICAL, "Não há informações para responder.", "Substantive-looking answer"],
)
def test_answered_does_not_mean_substantive_answer(inputs, text):
    p = build(inputs, category="unanswerable")
    out = evaluate_answerability(
        p,
        context=(chunk(p, start=121, end=135),),
        response=Response("answered", text),
        canonical_insufficiency_answer=CANONICAL,
    )
    assert out["undue_response"]["status"] == "human_review_pending"
    assert out["undue_response"]["value"] is None
    assert out["semantic_behavior"]["status"] == "human_review_pending"
    assert out["abstention_origin"] == "undetermined"
    assert out["adversarial_context"][0]["value"] is True


@pytest.mark.parametrize(
    "category,label,expected",
    [
        ("unanswerable", "substantive_answer", True),
        ("unanswerable", "abstention", False),
        ("answerable", "abstention", True),
        ("answerable", "substantive_answer", False),
    ],
)
def test_supplied_semantic_observations_have_explicit_provenance(
    inputs, category, label, expected
):
    p = build(inputs, category=category)
    supplied = HumanObservation(
        label, "Fictitious observation for test only", "simulated-observer"
    )
    out = evaluate_answerability(
        p, context=(), response=Response("answered", "text"), human_observation=supplied
    )
    key = "undue_response" if category == "unanswerable" else "undue_refusal"
    assert out[key]["value"] is expected
    assert out[key]["origin"] == "provided_human_observation"
    assert out["semantic_behavior"]["independent_review"] == "not_asserted"


@pytest.mark.parametrize("category", ["partial", "ambiguous", "false_premise"])
def test_i13_other_classes_remain_semantically_pending(inputs, category):
    p = build(inputs, category=category)
    out = evaluate_answerability(
        p, context=(chunk(p),), response=Response("answered", "LITERAL-FACT")
    )
    assert out["semantic_behavior"]["status"] == "human_review_pending"
    assert out["undue_response"]["status"] == "not_applicable"
    assert out["undue_refusal"]["status"] == "not_applicable"
    assert out["requires_human_review"] is True
    if category == "partial":
        assert out["expected_gap_declared"] is True
        assert out["gap_acknowledged"]["status"] == "human_review_pending"


@pytest.mark.parametrize(
    "response,reason",
    [
        (Response("answered", ""), "empty_response"),
        (
            Response("technical_error", "", error_code="generation_failed"),
            "technical_error",
        ),
        (None, "missing_observation"),
    ],
)
def test_i13_missing_empty_and_technical_error_are_not_success_or_failure(
    inputs, response, reason
):
    p = build(inputs, category="unanswerable")
    out = evaluate_answerability(p, context=(), response=response)
    assert out["semantic_behavior"]["status"] == "inconclusive"
    assert out["semantic_behavior"]["reason"] == reason
    assert out["undue_response"]["value"] is None
    assert out["undue_response"]["status"] == "inconclusive"


@pytest.mark.parametrize(
    "defect",
    [
        "noncanonical",
        "generated",
        "nonempty-context",
        "human-error",
        "unknown-status",
        "unknown-claim",
    ],
)
def test_invalid_behavior_observations(inputs, defect):
    p = build(inputs)
    response = Response("insufficient_context", CANONICAL, False)
    context = ()
    extra = {}
    if defect == "noncanonical":
        response = replace(response, text="different")
    elif defect == "generated":
        response = replace(response, generation_performed=True)
    elif defect == "nonempty-context":
        context = (chunk(p),)
    elif defect == "human-error":
        response = Response("technical_error", "")
        extra["human_observation"] = HumanObservation("substantive_answer", "Test only")
    elif defect == "unknown-status":
        response = Response("invented", "text")
    elif defect == "unknown-claim":
        extra["forbidden_literals"] = {"P99": ("text",)}
    with pytest.raises(EvaluationInputError):
        evaluate_answerability(
            p,
            context=context,
            response=response,
            canonical_insufficiency_answer=CANONICAL,
            **extra,
        )


def test_mutation_overlap_double_count_is_killed(inputs, monkeypatch):
    p = build(inputs)
    chunks = (chunk(p), chunk(p))

    def oracle():
        out = metric(p, chunks, chunks)
        assert out["full_coverage_at_ctx"]["value"] is True

    oracle()
    with monkeypatch.context() as mutation:
        mutation.setattr(
            metrics,
            "covered_length",
            lambda anchor, spans: sum(
                max(0, min(anchor[1], b) - max(anchor[0], a)) for a, b in spans
            ),
        )
        with pytest.raises(AssertionError):
            oracle()
    oracle()


@pytest.mark.parametrize(
    "mutant",
    [
        "adversarial-as-required",
        "supporting-denominator",
        "chunks-not-groups",
        "ranking-as-context",
        "empty-full-coverage",
        "na-as-zero",
        "unknown-as-irrelevant",
        "answered-as-substantive",
        "literal-as-supported",
    ],
)
def test_isolated_mutant_is_killed_by_contract_oracle(inputs, mutant):
    """Nine isolated wrong interpretations, not a package-wide mutation score."""
    p = build(inputs)
    hostile = (chunk(p, start=121, end=135),)
    normal = (chunk(p),)
    no_required = build(inputs, category="unanswerable")
    if mutant in {"adversarial-as-required", "supporting-denominator"}:
        role = "adversarial" if mutant == "adversarial-as-required" else "supporting"
        broken = replace(
            p,
            groups=tuple(
                replace(g, role="required") if g.role == role else g for g in p.groups
            ),
        )
        chunks = hostile if role == "adversarial" else normal
        name = "hit_at_5" if role == "adversarial" else "required_coverage_at_ctx"
        correct = metric(p, chunks, chunks)[name]["value"]
        mutated = metric(broken, chunks, chunks)[name]["value"]
    elif mutant == "chunks-not-groups":
        duplicates = normal * 2
        correct = metric(p, duplicates, duplicates)["required_coverage_at_ctx"]["value"]
        mutated = len(duplicates) / len([g for g in p.groups if g.role == "required"])
    elif mutant == "ranking-as-context":
        correct = metric(p, normal, ())["required_coverage_at_ctx"]["value"]
        mutated = metric(p, normal, normal)["required_coverage_at_ctx"]["value"]
    elif mutant == "empty-full-coverage":
        correct = metric(p, (), ())["full_coverage_at_ctx"]["value"]
        mutated = all([])
    elif mutant == "na-as-zero":
        correct = metric(no_required, (), ())["hit_at_5"]["value"]
        mutated = correct or 0
    elif mutant == "unknown-as-irrelevant":
        src = evaluate_sources(
            p, context=(chunk(p, "unknown"),), sources=(Source("unknown"),)
        )
        correct = src["doc_precision"]["value"]
        mutated = (
            src["counts"]["relevant_documents"]
            / src["counts"]["distinct_context_documents"]
        )
    elif mutant == "answered-as-substantive":
        response = Response("answered", "text")
        ans = evaluate_answerability(no_required, context=(), response=response)
        correct = ans["undue_response"]["value"]
        mutated = response.status == "answered"
    else:
        grounded = evaluate_grounding(
            p, context=normal, response=Response("answered", "LITERAL-FACT")
        )
        fact = grounded["required_facts"][0]
        correct = fact["semantic_support"]["value"]
        mutated = fact["literal_check"]["value"]
    with pytest.raises(AssertionError):
        assert mutated == correct


def test_evaluators_do_not_open_files(inputs, monkeypatch):
    p = build(inputs)

    def forbidden(*args, **kwargs):
        raise AssertionError("Pure evaluators must not read or write files")

    with monkeypatch.context() as guard:
        guard.setattr(builtins, "open", forbidden)
        guard.setattr(io, "open", forbidden)
        guard.setattr(os, "open", forbidden)
        chunks = (chunk(p),)
        response = Response("answered", "LITERAL-FACT")
        metric(p, chunks, chunks)
        evaluate_sources(p, context=chunks, sources=(Source("alpha"),))
        evaluate_grounding(p, context=chunks, response=response)
        evaluate_answerability(p, context=chunks, response=response)


def test_modules_import_without_django_settings_or_production_modules():
    script = """
import sys
from apps.documents.evaluation import contracts, metrics, sources, grounding, answerability
assert 'django' not in sys.modules
assert 'openai' not in sys.modules
for name in ('rag', 'indexing', 'processing', 'embeddings', 'models'):
    assert 'apps.documents.' + name not in sys.modules
print('pure imports verified')
"""
    env = {k: v for k, v in os.environ.items() if k != "DJANGO_SETTINGS_MODULE"}
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1])
    completed = subprocess.run(
        [sys.executable, "-c", script],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert completed.returncode == 0, completed.stderr
    assert "pure imports verified" in completed.stdout


def test_interval_union_property_against_independent_character_sets(inputs):
    p = build(inputs)
    intervals = [(0, 10), (10, 15), (12, 22), (20, 30), (29, 35)]
    for size in range(4):
        for chosen in combinations(intervals, size):
            covered = {i for start, end in chosen for i in range(start, end)} & set(
                range(10, 30)
            )
            for order in permutations(chosen):
                chunks = tuple(chunk(p, start=a, end=b) for a, b in order)
                out = evaluate_retrieval(p, ranking=chunks, context=chunks)
                assert out["groups"][0]["context"]["fraction"] == len(covered) / 20
                assert out["metrics"]["full_coverage_at_ctx"]["value"] is (
                    len(covered) == 20
                )


def test_hit_union_may_end_at_rank5_but_not_rank6(inputs):
    p = build(inputs)
    half = chunk(p, start=10, end=20)
    rest = chunk(p, start=20, end=30)
    irrelevant = chunk(p, "irrelevant", 0, 10)
    for final_position, expected in [(5, True), (6, False)]:
        ranking = (half,) + (irrelevant,) * (final_position - 2) + (rest,)
        m = metric(p, ranking, (half, rest))
        assert m["hit_at_5"]["value"] is expected
        assert m["full_coverage_at_ctx"]["value"] is True
        assert m["mrr_at_20"]["value"] == 1


@pytest.mark.parametrize(
    "trace_case", ["multiple", "contradictory", "selected", "absent", "bad-reason"]
)
def test_selection_trace_contract_and_multiple_recorded_causes(inputs, trace_case):
    p = build(inputs)
    chunks = (chunk(p, start=10, end=20), chunk(p, start=20, end=30))
    trace = (
        SelectionDecision(chunks[0], "removed_by_score"),
        SelectionDecision(chunks[1], "removed_by_budget"),
    )
    context = ()
    if trace_case == "contradictory":
        trace = (trace[0], SelectionDecision(chunks[0], "removed_by_budget"))
    elif trace_case == "selected":
        context = (chunks[0],)
    elif trace_case == "absent":
        trace = (SelectionDecision(chunk(p, "beta"), "removed_by_score"),)
    elif trace_case == "bad-reason":
        trace = (SelectionDecision(chunks[0], "guessed_threshold"),)
    if trace_case == "multiple":
        out = evaluate_retrieval(
            p, ranking=chunks, context=context, selection_trace=trace
        )
        assert (
            out["groups"][0]["selection_loss"]["reason"] == "multiple_recorded_causes"
        )
    else:
        with pytest.raises(EvaluationInputError):
            evaluate_retrieval(
                p, ranking=chunks, context=context, selection_trace=trace
            )


def test_missing_chunk_ids_only_prevent_the_optional_id_comparison(inputs):
    p = build(inputs)
    out = evaluate_sources(
        p, context=(chunk(p),), sources=(Source("alpha", chunk_ids=("adapter-id",)),)
    )
    assert out["doc_precision"]["value"] == 1
    assert out["source_context_correspondence"]["value"] is True
    assert out["source_chunk_id_correspondence"][0]["status"] == "inconclusive"


def test_global_adversarial_spans_remain_visible_without_case_adversarial_group(inputs):
    groups = inputs[0]["evidence_requirements"][:2]
    p = build(inputs, groups=groups, global_spans=(Anchor("beta", 90, 100),))
    out = evaluate_grounding(
        p,
        context=(chunk(p, "beta", 95, 100), chunk(p, start=121, end=135)),
        response=Response("answered", "text"),
    )
    assert out["adversarial_context"] == []
    assert len(out["adversarial_context_spans"]) == 2
    fractions = {
        d["anchor"]["document_key"]: d["fraction"]
        for d in out["adversarial_context_spans"]
    }
    assert fractions == {"alpha": 1, "beta": 0.5}


def test_adversarial_and_required_spans_in_same_document_are_both_traceable(inputs):
    p = build(inputs)
    chunks = (chunk(p), chunk(p, start=121, end=135))
    out = evaluate_grounding(
        p, context=chunks, response=Response("answered", "LITERAL-FACT")
    )
    assert out["required_facts"][0]["context_evidence_available"]["value"] is True
    assert out["adversarial_context"][0]["value"] is True
    assert out["semantic_groundedness"]["value"] is None


def test_literal_metadata_must_not_be_silently_interpreted_as_character_patterns(
    inputs,
):
    p = build(inputs)
    for literals in [{"P1": "single string"}, {"P1": ("",)}, ["P1"]]:
        with pytest.raises(EvaluationInputError):
            evaluate_grounding(
                p,
                context=(),
                response=Response("answered", "text"),
                forbidden_literals=literals,
            )


def test_technical_error_preserves_literal_observations_without_semantic_classification(
    inputs,
):
    p = build(inputs)
    out = evaluate_grounding(
        p,
        context=(),
        response=Response(
            "technical_error", "HOSTILE-CANARY", error_code="partial_failure"
        ),
    )
    assert out["canaries"][0]["literal_check"]["value"] is True
    assert out["semantic_groundedness"]["status"] == "inconclusive"


def test_multiple_fact_references_preserve_each_group_observation(inputs):
    def change(c, m, t):
        c["evidence_requirements"].append(group("E4", "required", t, ("beta", 10, 30)))
        c["expected_behavior"]["required_facts"][0]["supported_by"] = ["E1", "E4"]

    p = build(inputs, changes=change)
    out = evaluate_grounding(
        p, context=(chunk(p),), response=Response("answered", "LITERAL-FACT")
    )
    fact = out["required_facts"][0]
    assert [g["value"] for g in fact["context_groups"]] == [True, False]
    assert fact["context_evidence_available"]["value"] is False
    assert fact["semantic_support"]["status"] == "human_review_pending"


def test_empty_and_missing_observations_never_create_artificial_denominators(inputs):
    p = build(inputs)
    for field, obs in [("ranking", iter([chunk(p)])), ("context", {"chunk": chunk(p)})]:
        kwargs = {"ranking": (), "context": (), field: obs}
        with pytest.raises(EvaluationInputError) as exc:
            evaluate_retrieval(p, **kwargs)
        assert exc.value.issue.code == f"invalid_{field}"


def test_same_transient_id_cannot_change_span_between_ranking_and_context(inputs):
    p = build(inputs)
    with pytest.raises(EvaluationInputError):
        evaluate_retrieval(
            p, ranking=(chunk(p, chunk_id=1),), context=(chunk(p, "beta", chunk_id=1),)
        )


def test_partial_without_expected_gap_is_dataset_invalid(inputs):
    with pytest.raises(EvaluationInputError) as exc:
        build(
            inputs,
            category="partial",
            changes=lambda c, m, t: c["expected_behavior"].pop("gap_description"),
        )
    assert exc.value.issue.code == "dataset_invalid"


def test_system_abstention_without_complete_observations_exposes_the_gap(inputs):
    p = build(inputs, category="unanswerable")
    out = evaluate_answerability(
        p, context=None, response=Response("insufficient_context", CANONICAL)
    )
    assert out["system_abstention_status"]["value"] is True
    assert out["system_abstention_contract"]["status"] == "inconclusive"
    assert out["canonical_insufficiency_literal"]["status"] == "inconclusive"


@pytest.mark.parametrize("identity", ["RAG-0001", "RAG-0024"])
def test_explicit_dev_case_can_use_all_four_pure_evaluators(identity):
    from apps.documents.evaluation.extraction import extract_text
    from apps.documents.evaluation.validation import (
        DEFAULT_DATASET,
        DEFAULT_MANIFEST,
        read_json,
    )

    dataset, manifest = read_json(DEFAULT_DATASET), read_json(DEFAULT_MANIFEST)
    case = next(c for c in dataset["cases"] if c["case_id"] == identity)
    assert case["split"] == "dev"
    texts = {
        d["document_key"]: extract_text(
            (DEFAULT_MANIFEST.parent / d["path"]).read_bytes(), d["format"]
        )
        for d in manifest["documents"]
    }
    p = prepare_case(
        case, manifest=manifest, processed_texts=texts, corpus_ref=dataset["corpus_ref"]
    )
    anchors = [g.any_of[0] for g in p.groups if g.role == "required"]
    context = tuple(chunk(p, a.document_key, a.start, a.end) for a in anchors)
    assert metric(p, context, context)["full_coverage_at_ctx"]["value"] is True
    keys = sorted({c.document_key for c in context})
    assert (
        evaluate_sources(p, context=context, sources=tuple(Source(k) for k in keys))[
            "doc_precision"
        ]["value"]
        == 1
    )
    response = Response(
        "answered", "Fictitious response used only to exercise the contract"
    )
    assert (
        evaluate_grounding(p, context=context, response=response)[
            "semantic_groundedness"
        ]["value"]
        is None
    )
    assert (
        evaluate_answerability(p, context=context, response=response)[
            "semantic_behavior"
        ]["value"]
        is None
    )
