"""Claude matrix T-A01–T-H05: approved contract, never human certification."""

import copy
import json
from dataclasses import replace
from datetime import UTC, datetime

import pytest
from apps.conversations import knowledge_gap_domains as domains
from apps.conversations import knowledge_gaps as rules
from apps.conversations.knowledge_gap_configuration import digest

from .f05_fixtures import approved_test_policy


@pytest.fixture
def policy():
    return domains.DomainPolicy(
        999001,
        999002,
        ("segunda via do diploma", "segunda via do histórico"),
        tuple(domains.CATEGORIES),
        datetime(2026, 9, 1, tzinfo=UTC),
    )


def test_T_F01_nine_field_stub_cannot_authorize(policy):
    p = approved_test_policy(policy)
    assert len(json.loads(p.evidence_json)) == 9
    assert not domains.evidence_valid(p)


def test_T_A01_T_C01_T_F02_complete_recomputable_proposal(policy):
    from apps.conversations import knowledge_gap_census as census

    corpus = annotated_census(policy)
    report = census.evaluate_evidence(corpus, policy)
    assert census.verify_technical_evidence(report, policy)
    result = report["technical_evaluation_result"]
    assert result["census_count"] == 20
    assert result["adjudicated_errors"] == 0
    assert result["census_complete"] is True
    assert result["technical_census_result"] == "PASS"
    assert result["certification_decision"] == "NOT_CERTIFIED_EXTERNAL_REVIEW_REQUIRED"
    assert result["domain_approved"] is False
    assert result["publication_authorized"] is False
    p = replace(
        approved_test_policy(policy),
        evidence_json=json.dumps(report),
        evidence_digest=digest(report),
    )
    assert not domains.evidence_valid(p)


def annotated_census(policy):
    from apps.conversations import knowledge_gap_census as census

    corpus = census.prepare_census(policy)
    for row in corpus["records"]:
        category = rules.classify_in_policy(row["question"], policy)
        row.update(label_a=category, label_b=category, adjudicated_label=category)
    corpus["corpus_digest"] = census.corpus_digest(corpus)
    return corpus


def test_enumerator_complete_exact_and_deterministic(policy):
    from apps.conversations.knowledge_gap_census import enumerate_grammar

    grammar = enumerate_grammar(policy)
    assert len(grammar) == 20
    assert len({g.question for g in grammar}) == 20
    assert grammar == tuple(sorted(grammar))
    assert grammar == enumerate_grammar(
        replace(
            policy, subjects=policy.subjects[::-1], categories=policy.categories[::-1]
        )
    )
    for g in grammar:
        assert rules.classify_in_policy(g.question, policy) == g.category
        assert rules.classifier_text(g.question) == g.question
        for variant in (
            g.question.upper(),
            g.question + "?",
            "  " + g.question + " . ",
        ):
            assert rules.classify_in_policy(variant, policy) == g.category
            assert rules.classifier_text(variant) in {x.question for x in grammar}
    subset = enumerate_grammar(replace(policy, categories=("deadlines",)))
    assert len(subset) == 4
    assert {g.category for g in subset} == {"deadlines"}


@pytest.mark.parametrize("subjects", [("histórico", "historico"), ("   ",)])
def test_normalization_collisions_are_blockers(policy, subjects):
    from apps.conversations.knowledge_gap_census import enumerate_grammar

    with pytest.raises(ValueError):
        enumerate_grammar(replace(policy, subjects=subjects))


def test_unsupported_category_and_ambiguous_rules_are_blockers(policy, monkeypatch):
    from apps.conversations.knowledge_gap_census import enumerate_grammar

    with pytest.raises(ValueError):
        enumerate_grammar(replace(policy, categories=("invented",)))
    intents = copy.deepcopy(rules.INTENTS)
    intents["deadlines"] += (intents["procedures"][0],)
    monkeypatch.setattr(rules, "INTENTS", intents)
    with pytest.raises(ValueError):
        enumerate_grammar(policy)


def test_closed_match_contract_has_no_alternative_positive_path(policy, monkeypatch):
    from apps.conversations.knowledge_gap_census import enumerate_grammar

    question = "como solicitar segunda via do diploma"
    monkeypatch.setattr(rules, "grammar_candidates", lambda p: ())
    assert rules.classify_in_policy(question, policy) == "unknown"
    with pytest.raises(ValueError):
        enumerate_grammar(policy)


def test_alternative_classifier_is_a_blocker(policy, monkeypatch):
    from apps.conversations.knowledge_gap_census import enumerate_grammar

    monkeypatch.setattr(rules, "classify_in_policy", lambda q, p: "deadlines")
    with pytest.raises(ValueError):
        enumerate_grammar(policy)


@pytest.mark.parametrize(
    "defect",
    ["missing", "extra", "duplicate", "effective", "id", "label", "digest", "frozen"],
)
def test_T_A02_A05_T_C02_C04_T_E03_invalid_census(policy, defect):
    from apps.conversations import knowledge_gap_census as census

    corpus = annotated_census(policy)
    if defect == "missing":
        corpus["records"].pop()
    elif defect == "extra":
        row = copy.deepcopy(corpus["records"][0])
        row.update(id="extra", question="outra pergunta fora da gramatica")
        corpus["records"].append(row)
    elif defect in {"duplicate", "effective"}:
        row = copy.deepcopy(corpus["records"][0])
        row["id"] = "another_id"
        if defect == "effective":
            row["question"] = row["question"].upper() + "?"
        corpus["records"].append(row)
    elif defect == "id":
        corpus["records"][1]["id"] = corpus["records"][0]["id"]
    elif defect == "label":
        corpus["records"][0]["label_a"] = None
    elif defect == "digest":
        corpus["classifier_digest"] = "0" * 64
    else:
        corpus["records"][0]["adjudication_reference"] = "changed-after-freezing"
    if defect != "frozen":
        corpus["corpus_digest"] = census.corpus_digest(corpus)
    with pytest.raises(ValueError):
        census.evaluate_evidence(corpus, policy)


def test_T_A02_missing_schema_field(policy):
    from apps.conversations import knowledge_gap_census as census

    corpus = annotated_census(policy)
    corpus.pop("protocol_version")
    with pytest.raises(ValueError):
        census.evaluate_evidence(corpus, policy)


@pytest.mark.parametrize(
    "variant",
    [
        lambda q: q.upper() + "?",
        lambda q: q.replace("a", "á"),
        lambda q: '"' + q + '"',
        lambda q: "por favor me informe " + q,
        lambda q: "no contexto do atendimento " + q + " para fins de esclarecimento",
        lambda q: q + "\u2800",
        lambda q: q + "\u200b",
        lambda q: q.replace("a", "а"),
        lambda q: " " * 10 + q,
    ],
)
def test_T_B_text_variants_never_add_census_units(policy, variant):
    from apps.conversations import knowledge_gap_census as census

    corpus = annotated_census(policy)
    row = copy.deepcopy(corpus["records"][0])
    row.update(id="variant", question=variant(row["question"]))
    corpus["records"].append(row)
    corpus["corpus_digest"] = census.corpus_digest(corpus)
    with pytest.raises(ValueError):
        census.evaluate_evidence(corpus, policy)


def test_T_F03_forged_result_does_not_hide_wrong_label(policy):
    from apps.conversations import knowledge_gap_census as census

    report = census.evaluate_evidence(annotated_census(policy), policy)
    report["census"]["records"][0].update(
        label_a="unknown", label_b="unknown", adjudicated_label="unknown"
    )
    report["census"]["corpus_digest"] = census.corpus_digest(report["census"])
    assert not census.verify_technical_evidence(report, policy)
    report["final_certification_eligibility"] = True
    assert not census.verify_technical_evidence(report, policy)
    honest = census.evaluate_evidence(report["census"], policy)
    assert honest["technical_evaluation_result"]["adjudicated_errors"] == 1
    assert honest["technical_evaluation_result"]["technical_census_result"] == "FAIL"
    assert (
        honest["technical_evaluation_result"]["certification_decision"]
        == "NOT_CERTIFIED_EXTERNAL_REVIEW_REQUIRED"
    )


def test_T_F04_T_G04_classifier_policy_and_census_identity(policy, monkeypatch):
    from apps.conversations import knowledge_gap_census as census

    original = census.census_digest(policy)
    report = census.evaluate_evidence(annotated_census(policy), policy)
    changed = replace(policy, subjects=("outra entrega administrativa",))
    assert census.census_digest(changed) != original
    assert not census.verify_technical_evidence(report, changed)
    monkeypatch.setattr(rules, "MAX_QUESTION_LENGTH", 499)
    assert census.census_digest(policy) != original
    assert not census.verify_technical_evidence(report, policy)


def test_T_C05_C07_utility_groups_are_declarations(policy):
    from apps.conversations import knowledge_gap_census as census

    samples = [
        dict(
            id=f"u{i}",
            question=f"pedido administrativo variante {i}",
            reference_label="unknown",
            origin_group="one_declared_source",
            provenance="DEVELOPMENT ONLY",
        )
        for i in range(10)
    ]
    report = census.evaluate_utility(samples, policy)
    assert report["record_count"] == 10
    assert report["declared_origin_groups"] == 1
    assert report["independent_observations"] is None
    samples[0].pop("origin_group")
    with pytest.raises(ValueError):
        census.evaluate_utility(samples, policy)


def test_T_C06_adversarial_suite_cannot_inflate_census(policy):
    from apps.conversations import knowledge_gap_census as census

    corpus = annotated_census(policy)
    report = census.evaluate_evidence(
        corpus,
        policy,
        adversarial=[
            dict(id=f"a{i}", question=f"negative control {i}", expected_label="unknown")
            for i in range(100)
        ],
    )
    assert report["technical_evaluation_result"]["census_count"] == 20
    assert report["technical_evaluation_result"]["adversarial"]["record_count"] == 100
    assert census.verify_technical_evidence(report, policy)


def test_T_G01_G02_attestation_does_not_authorize_or_replace_census(policy):
    from apps.conversations import knowledge_gap_census as census

    corpus = annotated_census(policy)
    report = census.evaluate_evidence(corpus, policy)
    assert report["technical_evaluation_result"]["attestation_declared"] is False
    corpus["human_review"] = dict(
        reviewer_a="DECLARED-TEST-A",
        reviewer_b="DECLARED-TEST-B",
        independence_attestation="DEVELOPMENT ONLY - NOT VERIFIED",
    )
    corpus["corpus_digest"] = census.corpus_digest(corpus)
    declared = census.evaluate_evidence(corpus, policy)
    assert declared["technical_evaluation_result"]["attestation_declared"] is True
    assert declared["technical_evaluation_result"]["domain_approved"] is False
    corpus["records"].pop()
    corpus["corpus_digest"] = census.corpus_digest(corpus)
    with pytest.raises(ValueError):
        census.evaluate_evidence(corpus, policy)


def test_RR1g_existing_diversity_cannot_review_legitimate_subjects(policy):
    from apps.conversations.knowledge_gap_evaluation_text import (
        DiversityReviewRequired,
        diversity_preflight,
    )

    qs = ["como solicitar " + s for s in policy.subjects]
    assert all(rules.classify_in_policy(q, policy) == "procedures" for q in qs)
    with pytest.raises(DiversityReviewRequired):
        diversity_preflight(
            [dict(id=f"s{i}") for i in range(2)], qs, independent=False, human_review={}
        )


def test_RR1h_rehashed_substitution_does_not_supply_external_preregistration():
    from apps.conversations.knowledge_gap_evaluation import corpus_digest

    from .f05_pilot import build_pilot

    corpus = build_pilot()
    before = corpus_digest(corpus)
    corpus["samples"][-1]["provenance"] += " revised after inspecting results"
    after = corpus_digest(corpus)
    assert before != after
    # Either digest only identifies content; neither authenticates chronology.


def test_template_never_invents_reviewers_or_human_labels(policy):
    from apps.conversations import knowledge_gap_census as census

    template = census.prepare_census(policy)
    assert all(v is None for v in template["human_review"].values())
    assert all(
        row[k] is None
        for row in template["records"]
        for k in ("label_a", "label_b", "adjudicated_label")
    )
    with pytest.raises(ValueError):
        census.evaluate_evidence(template, policy)


@pytest.mark.parametrize("question", ["\u2800", "\u200b", "prаzo", "\n"])
def test_original_unicode_policy_remains_required_for_census_subjects(policy, question):
    from apps.conversations.knowledge_gap_census import enumerate_grammar

    with pytest.raises(ValueError):
        enumerate_grammar(replace(policy, subjects=(question,)))


@pytest.mark.parametrize("subject", ["x" * 501, "servico?", "\ufb03"])
def test_unreviewable_terminals_are_explicit_blockers(policy, subject):
    from apps.conversations.knowledge_gap_census import enumerate_grammar

    with pytest.raises(ValueError):
        enumerate_grammar(replace(policy, subjects=(subject,)))


def test_T_A04_taxonomy_protocol_and_policy_changes_invalidate_identity(
    policy, monkeypatch
):
    from apps.conversations import knowledge_gap_census as census

    original = census.census_digest(policy)
    for changed in (
        replace(policy, policy_revision="changed"),
        replace(policy, categories=("deadlines",)),
        replace(policy, institution_id=999003),
        replace(policy, assistant_id=999004),
        replace(policy, effective_from=datetime(2026, 10, 1, tzinfo=UTC)),
    ):
        assert census.census_digest(changed) != original
    with monkeypatch.context() as m:
        m.setattr(domains, "TAXONOMY_VERSION", domains.TAXONOMY_VERSION + 1)
        assert census.census_digest(policy) != original
    with monkeypatch.context() as m:
        m.setattr(census, "PROTOCOL_VERSION", "different-proposal")
        assert census.census_digest(policy) != original


def test_T_A03_strict_json_rejects_duplicate_keys_and_nonfinite_values(policy):
    from apps.conversations import knowledge_gap_census as census

    report = census.evaluate_evidence(annotated_census(policy), policy)
    assert census.verify_technical_evidence(json.dumps(report), policy)
    source = json.dumps(report)
    assert not census.verify_technical_evidence(
        '{"report_version":2,' + source[1:], policy
    )
    assert not census.verify_technical_evidence(
        source.replace('"census_count": 20', '"census_count": NaN'), policy
    )
    assert not census.verify_technical_evidence(
        source.replace('"report_version": 2', '"report_version": true'), policy
    )
    assert not census.verify_technical_evidence(
        source.replace('"census_count": 20', '"census_count": 20.0'), policy
    )


@pytest.mark.parametrize(
    "field",
    [
        "census_complete",
        "census_count",
        "adjudicated_errors",
        "categories",
        "confusion_matrix",
        "attestation_declared",
        "attestation_verified",
        "domain_approved",
        "publication_authorized",
        "certification_decision",
    ],
)
def test_T_F02_F03_every_result_is_recomputed(policy, field):
    from apps.conversations import knowledge_gap_census as census

    report = census.evaluate_evidence(annotated_census(policy), policy)
    report["technical_evaluation_result"][field] = "forged-success"
    assert not census.verify_technical_evidence(report, policy)


def test_T_E04_old_report_invalid_after_replacement_even_when_rehashed(policy):
    from apps.conversations import knowledge_gap_census as census

    report = census.evaluate_evidence(annotated_census(policy), policy)
    # Replacing a census record is never allowed, even with a new ID and digest.
    row = report["census"]["records"][0]
    row.update(id="replacement", question="outra pergunta administrativa")
    report["census"]["corpus_revision"] = "proposal-2"
    report["census"]["corpus_digest"] = census.corpus_digest(report["census"])
    assert not census.verify_technical_evidence(report, policy)


def test_disagreement_and_adjudication_are_recomputed(policy):
    from apps.conversations import knowledge_gap_census as census

    corpus = annotated_census(policy)
    corpus["records"][0]["label_b"] = "unknown"
    corpus["corpus_digest"] = census.corpus_digest(corpus)
    with pytest.raises(ValueError, match="adjudication"):
        census.evaluate_evidence(corpus, policy)
    corpus["records"][0]["adjudication_reference"] = (
        "DEVELOPMENT ONLY - recorded disagreement"
    )
    corpus["corpus_digest"] = census.corpus_digest(corpus)
    result = census.evaluate_evidence(corpus, policy)["technical_evaluation_result"]
    assert result["disagreements"] == 1
    assert result["adjudicated_errors"] == 0


@pytest.mark.django_db
def test_T_G03_recomputed_proposal_and_declared_approvals_cannot_publish(
    policy, monkeypatch
):
    from apps.conversations import knowledge_gap_census as census
    from apps.conversations.knowledge_gap_configuration import (
        classifier_digest,
        policy_digest,
    )
    from apps.institutions import cohort_reporting, disclosure
    from django.conf import settings

    report = census.evaluate_evidence(annotated_census(policy), policy)
    p = replace(
        policy,
        independently_validated=True,
        publication_approved=True,
        approved_from=policy.effective_from,
        evidence_json=json.dumps(report),
        evidence_digest=digest(report),
        validated_classifier_digest=classifier_digest(),
        validated_policy_digest=policy_digest(policy),
    )
    monkeypatch.setattr(domains, "DOMAIN_POLICIES", (p,))
    assert census.verify_technical_evidence(report, policy)
    assert not domains.evidence_valid(p)
    assert not domains.capture_evidence_compatible()
    assert not domains.publishable_policies(
        p.institution_id, start=policy.effective_from
    )
    assert settings.CLARUS_KNOWLEDGE_CAPTURE_ENABLED is False
    assert disclosure.THEMES_RELEASE_APPROVED is False
    assert disclosure.THEMES_CLASSIFIER_INDEPENDENTLY_VALIDATED is False
    assert disclosure.THEMES_PRODUCT_PRIVACY_APPROVED is False
    assert cohort_reporting.COHORT_RELEASE_APPROVED is False
    assert cohort_reporting.THEMATIC_COHORT_COVERAGE_APPROVED is False


def test_historical_artifacts_are_preserved_and_never_authorize(policy):
    from pathlib import Path

    from apps.conversations import knowledge_gap_census as census

    root = Path(__file__).resolve().parents[2]
    for path in (
        root / "docs/bk-019-f05-development-report.json",
        root / "backend/tests/fixtures/f05_administrative_development.json",
    ):
        before = path.read_bytes()
        assert not census.verify_technical_evidence(before.decode("utf-8"), policy)
        assert not domains.evidence_valid(
            replace(policy, evidence_json=before.decode("utf-8"))
        )
        assert path.read_bytes() == before


def test_legacy_full_success_claims_remain_non_authorizing(monkeypatch):
    from apps.conversations.knowledge_gap_evaluation import evaluate

    from .test_f05_review_evaluation import (
        isolate_arithmetic_diversity,
        seal,
        structural_decision_fixture,
    )

    isolate_arithmetic_diversity(monkeypatch)
    corpus = structural_decision_fixture()
    seal(corpus)
    report = evaluate(corpus)
    assert report["metrics_gates_pass"] is True
    assert report["legacy_declared_criteria_consistent"] is True
    assert report["all_required_gates_pass"] is False
    assert report["final_certification_eligibility"] is False
    assert report["domain_approved"] is False
    assert report["publication_authorized"] is False
