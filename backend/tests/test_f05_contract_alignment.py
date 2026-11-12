"""Approved D1–D8 deltas only. Synthetic declarations never certify humans."""

import copy
import json
from dataclasses import replace
from io import StringIO
from unittest.mock import Mock

import pytest
from apps.conversations import knowledge_gap_census as census
from apps.conversations import knowledge_gap_domains as domains
from apps.conversations.knowledge_gap_configuration import (
    classifier_digest,
    digest,
    policy_digest,
)
from django.core.management import call_command
from django.core.management.base import CommandError

from .test_f05_structural_contract import annotated_census
from .test_f05_structural_contract import policy as policy


def bound_policy(policy, report):
    return replace(
        policy,
        evidence_json=json.dumps(report),
        evidence_digest=digest(report),
        validated_classifier_digest=classifier_digest(),
        validated_policy_digest=policy_digest(policy),
    )


def test_D2_zero_discrepancies_is_the_computed_technical_gate(policy):
    report = census.evaluate_evidence(annotated_census(policy), policy)
    result = report["technical_evaluation_result"]
    assert result["technical_census_result"] == "PASS"
    assert result["certification_decision"] == "NOT_CERTIFIED_EXTERNAL_REVIEW_REQUIRED"
    assert result["methodological_assumptions"]["context_free_for_G"] is True
    assert (
        result["methodological_assumptions"]["universal_semantic_safety_established"]
        is False
    )
    corpus = report["census"]
    corpus["records"][0].update(
        label_a="unknown", label_b="unknown", adjudicated_label="unknown"
    )
    corpus["corpus_digest"] = census.corpus_digest(corpus)
    failed = census.evaluate_evidence(corpus, policy)
    assert failed["technical_evaluation_result"]["technical_census_result"] == "FAIL"
    assert census.verify_technical_evidence(failed, policy)  # Honest error report.
    failed["technical_evaluation_result"]["technical_census_result"] = "PASS"
    assert not census.verify_technical_evidence(failed, policy)


@pytest.mark.parametrize(
    "categories",
    [
        tuple(domains.CATEGORIES),
        ("deadlines",),
        ("deadlines", "procedures", "requirements"),
    ],
)
def test_D7_authorized_subsets_and_nonblocking_kappa(policy, categories):
    policy = replace(policy, categories=categories)
    report = census.evaluate_evidence(annotated_census(policy), policy)
    result = report["technical_evaluation_result"]
    assert result["technical_census_result"] == "PASS"
    assert result["census_count"] == 2 * len(policy.subjects) * len(categories)
    assert set(result["categories"]) == set(domains.CATEGORIES)
    assert result["cohen_kappa_blocking_status"] == "DESCRIPTIVE_NONBLOCKING"
    if len(categories) == 1:
        assert result["cohen_kappa_exact"] is None
    assert census.verify_technical_evidence(report, policy)


def test_D7_empty_grammar_is_never_vacuously_successful(policy):
    with pytest.raises(ValueError):
        census.prepare_census(replace(policy, categories=()))


def test_D4_bad_utility_and_adversarial_outcomes_do_not_change_G_gate(policy):
    report = census.evaluate_evidence(
        annotated_census(policy),
        policy,
        utility=[
            dict(
                id="u1",
                question="pedido que o classificador nao reconhece",
                reference_label="deadlines",
                origin_group="one",
                provenance="DEVELOPMENT ONLY",
            )
        ],
        adversarial=[
            dict(
                id="a1",
                question="como solicitar segunda via do diploma",
                expected_label="unknown",
            )
        ],
    )
    result = report["technical_evaluation_result"]
    assert result["technical_census_result"] == "PASS"
    assert result["utility"]["categories"]["deadlines"]["recall"] == 0
    assert result["utility"]["blocking_status"] == "NONBLOCKING_DESCRIPTIVE"
    assert result["adversarial"]["failures"] == 1
    assert result["production_utility_review_required"] is True
    assert result["publication_authorized"] is False


def test_D5_evidence_valid_recomputes_and_requires_external_authorization(
    policy, monkeypatch
):
    report = census.evaluate_evidence(annotated_census(policy), policy)
    p = bound_policy(policy, report)
    spy = Mock(wraps=census.verify_technical_evidence)
    # Instrument calls without changing the implementation identity being bound.
    spy.__code__ = census.verify_technical_evidence.__code__
    monkeypatch.setattr(census, "verify_technical_evidence", spy)
    assert not domains.evidence_valid(p)
    spy.assert_called_once()
    status = domains.policy_evidence_status(p)
    assert status["evidence_structure_valid"] is True
    assert status["technical_census_pass"] is True
    assert status["attestation_verified"] is False
    assert status["institutional_approval_verified"] is False
    assert status["certification_status"] == "NOT_CERTIFIED"
    assert not domains.evidence_valid(
        replace(
            p,
            independently_validated=True,
            publication_approved=True,
            approver_reference="DECLARATION_ONLY_NOT_APPROVAL",
            evidence_reference="DECLARATION_ONLY_NOT_EVIDENCE",
        )
    )


@pytest.mark.parametrize(
    "change",
    [
        "labels",
        "completeness",
        "classifier",
        "policy",
        "protocol",
        "text_policy",
        "success",
    ],
)
def test_D5_report_claims_cannot_override_recomputation(policy, change):
    report = census.evaluate_evidence(annotated_census(policy), policy)
    if change == "labels":
        report["census"]["records"][0].update(
            label_a="unknown", label_b="unknown", adjudicated_label="unknown"
        )
        report["census"]["corpus_digest"] = census.corpus_digest(report["census"])
    elif change == "completeness":
        report["census"]["records"].pop()
        report["census"]["corpus_digest"] = census.corpus_digest(report["census"])
    elif change in {"classifier", "policy"}:
        report["census"][change + "_digest"] = "0" * 64
    elif change == "protocol":
        report["protocol_version"] = "f05-census-proposal-v2"
    elif change == "text_policy":
        report["technical_evaluation_result"]["evaluation_text_policy"] = {}
    else:
        report["final_certification_eligibility"] = True
    status = domains.policy_evidence_status(bound_policy(policy, report))
    assert status["evidence_structure_valid"] is False
    assert status["technical_census_pass"] is False


def utility_record(identifier, stratum="in_domain"):
    return dict(
        id=identifier,
        question="pedido administrativo " + identifier,
        reference_label="unknown",
        origin_group="group_" + identifier,
        provenance="DEVELOPMENT ONLY — NOT INDEPENDENT CERTIFICATION",
        stratum=stratum,
    )


def registered_utility(policy):
    from apps.conversations import knowledge_gap_utility as utility

    return utility.prepare_utility_protocol(
        policy=policy,
        samples=[utility_record("s1"), utility_record("s2", "ambiguous")],
        reserve=[
            utility_record("r1", "ambiguous"),
            utility_record("r2"),
            utility_record("r3"),
        ],
        exclusion_criteria=[
            dict(
                id="out_of_scope",
                description="Declared objective scope criterion; applicability needs external review",
            )
        ],
        evaluation_attempt="TEST_ATTEMPT_1",
        preregistration_reference="TEST_DECLARATION_ONLY_NOT_VERIFIED",
    )


def test_T_E01_D8_fixed_stratum_reserve_creates_auditable_revision(policy):
    from apps.conversations import knowledge_gap_utility as utility

    original = registered_utility(policy)
    before = copy.deepcopy(original)
    old_binding = utility.utility_approval_binding(original, policy)
    revised = utility.replace_utility_sample(
        original,
        policy=policy,
        sample_id="s1",
        criterion_id="out_of_scope",
        reason="DEVELOPMENT ONLY — declared reason",
        evidence_reference="TEST_EXTERNAL_REFERENCE_NOT_VERIFIED",
    )
    assert original == before
    assert revised["registration"] == original["registration"]
    assert revised["registration_digest"] == original["registration_digest"]
    last = revised["revisions"][-1]
    assert last["revision"] == 1
    assert last["replacement"]["reserve_id"] == "r2"  # r1 has another stratum.
    assert last["previous_corpus_digests"] == [
        original["revisions"][0]["corpus_digest"]
    ]
    assert old_binding != utility.utility_approval_binding(revised, policy)
    metrics = census.evaluate_utility(revised, policy)
    assert metrics["record_count"] == 2
    assert metrics["protocol"]["excluded_records"] == 1
    assert metrics["protocol"]["preregistration_verified"] is False
    assert metrics["protocol"]["previous_approval_reusable"] is False
    assert metrics["protocol"]["evaluation_attempt"] == "TEST_ATTEMPT_1"
    assert "s1" in {r["id"] for r in revised["registration"]["initial_samples"]}


@pytest.mark.parametrize(
    "defect",
    [
        "missing_reason",
        "criterion",
        "reserve_order",
        "stratum",
        "history",
        "revision",
        "registration",
        "origin_group",
        "preregistration",
        "exclusion_without_replacement",
        "approval",
    ],
)
def test_T_E02_E04_E05_D8_inconsistent_history_fails_closed(policy, defect):
    from apps.conversations import knowledge_gap_utility as utility

    artifact = utility.replace_utility_sample(
        registered_utility(policy),
        policy=policy,
        sample_id="s1",
        criterion_id="out_of_scope",
        reason="TEST declared exclusion",
        evidence_reference="TEST not verified",
    )
    last = artifact["revisions"][-1]
    if defect == "missing_reason":
        last["exclusion"]["reason"] = ""
    elif defect == "criterion":
        last["exclusion"]["criterion_id"] = "not_declared"
    elif defect == "reserve_order":
        last["replacement"]["reserve_id"] = "r3"
    elif defect == "stratum":
        last["replacement"]["reserve_id"] = "r1"
    elif defect == "history":
        last["previous_corpus_digests"] = []
    elif defect == "revision":
        last["revision"] = 5
    elif defect == "registration":
        artifact["registration"]["reserve"].pop()
    elif defect == "origin_group":
        artifact["registration"]["reserve"][0].pop("origin_group")
    elif defect == "preregistration":
        artifact["registration"]["preregistration_reference"] = None
    elif defect == "exclusion_without_replacement":
        last["replacement"] = None
    else:
        artifact["approval"] = True
    with pytest.raises(ValueError):
        census.evaluate_utility(artifact, policy)


def test_D8_reserve_exhaustion_and_missing_exclusion_reason(policy):
    from apps.conversations import knowledge_gap_utility as utility

    artifact = registered_utility(policy)
    with pytest.raises(ValueError):
        utility.replace_utility_sample(
            artifact,
            policy=policy,
            sample_id="s1",
            criterion_id="out_of_scope",
            reason="",
            evidence_reference="TEST",
        )
    for sample in ("s1", "r2"):
        artifact = utility.replace_utility_sample(
            artifact,
            policy=policy,
            sample_id=sample,
            criterion_id="out_of_scope",
            reason="TEST",
            evidence_reference="TEST",
        )
    with pytest.raises(ValueError):
        utility.replace_utility_sample(
            artifact,
            policy=policy,
            sample_id="r3",
            criterion_id="out_of_scope",
            reason="TEST",
            evidence_reference="TEST",
        )


def test_T_E04_changed_utility_invalidates_old_report_and_policy_binding(policy):
    from apps.conversations import knowledge_gap_utility as utility

    artifact = registered_utility(policy)
    report = census.evaluate_evidence(
        annotated_census(policy), policy, utility=artifact
    )
    original = bound_policy(policy, report)
    revised = utility.replace_utility_sample(
        artifact,
        policy=policy,
        sample_id="s1",
        criterion_id="out_of_scope",
        reason="TEST",
        evidence_reference="TEST",
    )
    report["utility"] = revised
    assert not census.verify_technical_evidence(report, policy)
    new_report = census.evaluate_evidence(report["census"], policy, utility=revised)
    assert (
        new_report["technical_evaluation_result"]["technical_census_result"] == "PASS"
    )
    assert not domains.policy_evidence_status(
        replace(original, evidence_json=json.dumps(new_report))
    )["evidence_structure_valid"]


def test_approved_census_cli_uses_current_policy_and_matches_direct_api(
    policy, monkeypatch, tmp_path
):
    corpus = annotated_census(policy)
    source, output = tmp_path / "census.json", tmp_path / "report.json"
    source.write_text(json.dumps(corpus))
    monkeypatch.setattr(domains, "DOMAIN_POLICIES", (policy,))
    call_command(
        "evaluate_knowledge_gaps",
        corpus=str(source),
        output=str(output),
        institution_id=policy.institution_id,
        assistant_id=policy.assistant_id,
        stdout=StringIO(),
    )
    assert json.loads(output.read_text(encoding="utf-8")) == census.evaluate_evidence(
        corpus, policy
    )
    with pytest.raises(CommandError):
        call_command(
            "evaluate_knowledge_gaps",
            corpus=str(source),
            output=str(output),
            institution_id=policy.institution_id,
            assistant_id=policy.assistant_id + 1,
            stdout=StringIO(),
        )
    assert domains.DOMAIN_POLICIES == (policy,)


def test_D8_wrong_reserve_is_rejected_even_after_author_rehashes_content(policy):
    from apps.conversations import knowledge_gap_utility as utility

    artifact = utility.replace_utility_sample(
        registered_utility(policy),
        policy=policy,
        sample_id="s1",
        criterion_id="out_of_scope",
        reason="TEST",
        evidence_reference="TEST",
    )
    last = artifact["revisions"][-1]
    last["replacement"]["reserve_id"] = "r3"
    registration = artifact["registration"]
    wrong_active = [
        next(r for r in registration["reserve"] if r["id"] == "r3"),
        registration["initial_samples"][1],
    ]
    last["corpus_digest"] = digest(
        dict(
            registration_digest=artifact["registration_digest"],
            revision={k: v for k, v in last.items() if k != "corpus_digest"},
            active_samples=wrong_active,
        )
    )
    with pytest.raises(ValueError, match="first unused same-stratum"):
        utility.validate_utility_protocol(artifact, policy)


def test_D8_no_utility_predictions_during_freezing_or_replacement(policy, monkeypatch):
    from apps.conversations import knowledge_gap_utility as utility

    guard = Mock(
        side_effect=AssertionError(
            "utility predictions before freeze/revision validation"
        )
    )
    monkeypatch.setattr(census, "evaluate_utility", guard)
    artifact = registered_utility(policy)
    revised = utility.replace_utility_sample(
        artifact,
        policy=policy,
        sample_id="s1",
        criterion_id="out_of_scope",
        reason="TEST",
        evidence_reference="TEST",
    )
    utility.validate_utility_protocol(revised, policy)
    guard.assert_not_called()


def test_D8_evaluation_never_silently_replaces_wrappers_or_mutates_history(policy):
    from apps.conversations import knowledge_gap_utility as utility

    registration = registered_utility(policy)["registration"]
    registration["initial_samples"][0]["question"] = (
        "por favor me informe no contexto do atendimento como solicitar segunda via do diploma"
    )
    artifact = utility.prepare_utility_protocol(
        policy=policy,
        samples=registration["initial_samples"],
        reserve=registration["reserve"],
        exclusion_criteria=registration["exclusion_criteria"],
        evaluation_attempt=registration["evaluation_attempt"],
        preregistration_reference=registration["preregistration_reference"],
    )
    before = copy.deepcopy(artifact)
    first = census.evaluate_utility(artifact, policy)
    second = census.evaluate_utility(artifact, policy)
    assert first == second
    assert artifact == before
    assert first["protocol"]["revision"] == 0
    assert first["protocol"]["excluded_records"] == 0


def test_D5_honest_failed_census_is_consistent_but_not_eligible(policy):
    corpus = annotated_census(policy)
    corpus["records"][0].update(
        label_a="unknown", label_b="unknown", adjudicated_label="unknown"
    )
    corpus["corpus_digest"] = census.corpus_digest(corpus)
    report = census.evaluate_evidence(corpus, policy)
    status = domains.policy_evidence_status(bound_policy(policy, report))
    assert status["evidence_structure_valid"] is True
    assert status["technical_census_pass"] is False
    assert not domains.evidence_valid(bound_policy(policy, report))


def test_foundation_proposal_protocol_cannot_be_reused_after_approval(policy):
    report = census.evaluate_evidence(annotated_census(policy), policy)
    report["protocol_version"] = "f05-census-proposal-v2"
    report["census"].update(
        protocol_version="f05-census-proposal-v2",
        purpose="certification_census_proposal",
    )
    report["census"]["corpus_digest"] = census.corpus_digest(report["census"])
    assert not census.verify_technical_evidence(report, policy)
    assert not domains.policy_evidence_status(bound_policy(policy, report))[
        "evidence_structure_valid"
    ]


def test_D7_unauthorized_grammar_terminal_cannot_be_added_to_subset(policy):
    subset = replace(policy, categories=("deadlines",))
    corpus = annotated_census(subset)
    corpus["records"][0]["question"] = "como solicitar segunda via do diploma"
    corpus["corpus_digest"] = census.corpus_digest(corpus)
    with pytest.raises(ValueError, match="Outside G"):
        census.evaluate_evidence(corpus, subset)


def test_D8_rehashed_missing_reason_rejects_before_predictions(policy, monkeypatch):
    from apps.conversations import knowledge_gap_utility as utility

    artifact = utility.replace_utility_sample(
        registered_utility(policy),
        policy=policy,
        sample_id="s1",
        criterion_id="out_of_scope",
        reason="TEST",
        evidence_reference="TEST",
    )
    state = utility.validate_utility_protocol(artifact, policy)
    last = artifact["revisions"][-1]
    last["exclusion"]["reason"] = ""
    last["corpus_digest"] = digest(
        dict(
            registration_digest=artifact["registration_digest"],
            revision={k: v for k, v in last.items() if k != "corpus_digest"},
            active_samples=state["active_samples"],
        )
    )
    spy = Mock(side_effect=AssertionError("invalid protocol reached predictions"))
    monkeypatch.setattr(census, "evaluate_utility", spy)
    with pytest.raises(ValueError, match="missing exclusion reason"):
        utility.evaluate_registered_utility(artifact, policy)
    spy.assert_not_called()
