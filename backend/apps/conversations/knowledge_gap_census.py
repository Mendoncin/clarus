"""Approved D1–D8 finite census. Technical evaluation never authorizes humans.

G contains canonical classifier-effective representatives, not every raw Unicode,
case or punctuation spelling. Closed matching establishes coverage of positive
representations only. It does not establish contextual semantic safety, reviewer
independence, representative sampling or absence of selection bias.
"""

import copy
import json
import re
from dataclasses import dataclass
from datetime import datetime

from . import knowledge_gaps as rules
from .knowledge_gap_configuration import (
    CONFIGURATION_VERSION,
    canonical_json,
    classifier_digest,
    code_value,
    digest,
    policy_digest,
)
from .knowledge_gap_domains import CATEGORIES, TAXONOMY_VERSION, DomainPolicy
from .knowledge_gap_evaluation_text import (
    MAX_CORPUS_CODEPOINTS,
    canonical_question,
    policy_metadata,
    unicode_policy,
)
from .knowledge_gap_statistics import kappa

SCHEMA_VERSION = 2
PROTOCOL_VERSION = "f05-census-v2"
CERTIFICATION_STATUS = "NOT_CERTIFIED_EXTERNAL_REVIEW_REQUIRED"
NOTICE = "TECHNICAL EVALUATION — NOT HUMAN CERTIFICATION"
APPROVED_CONTRACT = {
    "D1": "COMPLETE_EFFECTIVE_G",
    "D2": "ZERO_ADJUDICATED_DISCREPANCIES",
    "D3": "CONTEXT_FREE_FOR_G_ONLY",
    "D4": "UTILITY_NONBLOCKING_TECHNICAL_PREPARATION_REVIEW_BEFORE_PRODUCTION",
    "D5": "EXTERNALLY_VERIFIABLE_HUMAN_AND_DISTINCT_INSTITUTIONAL_AUTHORIZATION",
    "D6": "ADVERSARIAL_REGRESSIONS_OUTSIDE_CENSUS_N",
    "D7": "AUTHORIZED_SUBSETS_OF_FIVE_GLOBAL_CATEGORIES",
    "D8": "PREREGISTERED_FIXED_RESERVE_AND_AUDITABLE_REVISIONS",
}
LABELS = (*CATEGORIES, "unknown")
CENSUS_KEYS = {
    "schema_version",
    "protocol_version",
    "protocol_digest",
    "purpose",
    "classifier_digest",
    "policy_digest",
    "census_digest",
    "corpus_revision",
    "records",
    "human_review",
    "corpus_digest",
}
RECORD_KEYS = {
    "id",
    "question",
    "label_a",
    "label_b",
    "adjudicated_label",
    "adjudication_reference",
}
HUMAN_KEYS = {"reviewer_a", "reviewer_b", "independence_attestation"}
REPORT_KEYS = {
    "report_version",
    "protocol_version",
    "protocol_digest",
    "notice",
    "census",
    "utility",
    "adversarial",
    "technical_evaluation_result",
}


@dataclass(frozen=True, order=True)
class GrammarElement:
    question: str
    category: str


def enumerate_grammar(policy):
    """Enumerate actual runtime terminals; unsafe/unrepresentable policies block.

    Runtime consumes grammar_candidates and can return a category only for an
    exact, unambiguous terminal. Enumeration rejects collisions rather than
    hiding them. It never consults evaluation samples or persisted USER text.
    """
    unicode_policy()
    if (
        rules.classify is not rules.CLASSIFIER_ROUTER
        or rules.classify_in_policy is not rules.CLOSED_CLASSIFIER
    ):
        raise ValueError("Alternative classifier path: completeness not established")
    if (
        not isinstance(policy, DomainPolicy)
        or policy.active is not True
        or not isinstance(policy.effective_from, datetime)
        or policy.effective_from.tzinfo is None
        or not isinstance(policy.policy_revision, str)
        or not 1 <= len(policy.policy_revision) <= 64
        or not policy.policy_revision.strip()
        or not isinstance(policy.subjects, (tuple, list))
        or not policy.subjects
        or not isinstance(policy.categories, (tuple, list))
        or not policy.categories
        or any(
            not isinstance(c, str) or c not in CATEGORIES or c not in rules.INTENTS
            for c in policy.categories
        )
        or len(set(policy.categories)) != len(policy.categories)
        or any(not isinstance(s, str) or not s.strip() for s in policy.subjects)
    ):
        raise ValueError("Unsupported domain definition")
    for subject in policy.subjects:
        canonical_question(subject)  # Original Unicode repertoire, never repair.
    subjects = [rules.normalize(s) for s in policy.subjects]
    if any(not s for s in subjects) or len(set(subjects)) != len(subjects):
        raise ValueError("Normalized subject collision or empty subject")
    grammar = {}
    for question, category in rules.grammar_candidates(policy):
        canonical_question(question)
        if question in grammar:
            raise ValueError("Positive grammar collision")
        # An inaccessible or noncanonical terminal is a blocker, never silently
        # omitted. In particular, do not guess inverses of Unicode normalization
        # to squeeze an overlength terminal through the runtime length guard.
        if (
            rules.classifier_text(question) != question
            or rules.classify_in_policy(question, policy) != category
        ):
            raise ValueError("Positive terminal cannot be reviewed canonically")
        grammar[question] = category
    if not grammar:
        raise ValueError("Empty positive grammar: completeness not established")
    return tuple(sorted(GrammarElement(q, c) for q, c in grammar.items()))


def protocol_digest():
    """Approved method identity; never authentication or human approval."""
    from .knowledge_gap_utility import utility_protocol_digest

    return digest(
        dict(
            version=PROTOCOL_VERSION,
            schema_version=SCHEMA_VERSION,
            census_fields=sorted(CENSUS_KEYS),
            record_fields=sorted(RECORD_KEYS),
            human_fields=sorted(HUMAN_KEYS),
            report_fields=sorted(REPORT_KEYS),
            approved_contract=APPROVED_CONTRACT,
            utility_protocol_digest=utility_protocol_digest(),
            implementation=[
                code_value(fn.__code__)
                for fn in (
                    enumerate_grammar,
                    census_manifest,
                    corpus_digest,
                    prepare_census,
                    _fields,
                    _reference,
                    _identifier,
                    _matrix,
                    _validate_census,
                    evaluate_utility,
                    evaluate_adversarial,
                    evaluate_evidence,
                    verify_technical_evidence,
                    load_evidence_json,
                    kappa,
                )
            ],
        )
    )


def census_manifest(policy):
    return dict(
        protocol_version=PROTOCOL_VERSION,
        protocol_digest=protocol_digest(),
        configuration_version=CONFIGURATION_VERSION,
        classifier_digest=classifier_digest(),
        policy_digest=policy_digest(policy),
        taxonomy=dict(version=TAXONOMY_VERSION, categories=CATEGORIES),
        evaluation_text_policy=policy_metadata(),
        grammar=[
            dict(question=g.question, expected_category=g.category)
            for g in enumerate_grammar(policy)
        ],
    )


def census_digest(policy):
    return digest(census_manifest(policy))


def corpus_digest(corpus):
    """Frozen annotation content; rehashing does not authenticate preregistration."""
    body = {k: v for k, v in corpus.items() if k != "corpus_digest"}
    body["records"] = sorted(body["records"], key=lambda row: row["id"])
    return digest(body)


def prepare_census(policy):
    """Unlabeled template only. Never derive human labels from predictions."""
    manifest = census_manifest(policy)
    corpus = dict(
        schema_version=SCHEMA_VERSION,
        protocol_version=PROTOCOL_VERSION,
        protocol_digest=manifest["protocol_digest"],
        purpose="certification_census",
        classifier_digest=manifest["classifier_digest"],
        policy_digest=manifest["policy_digest"],
        census_digest=digest(manifest),
        corpus_revision="census-1",
        records=[
            dict(
                id="g_" + digest(dict(question=g["question"])),
                question=g["question"],
                label_a=None,
                label_b=None,
                adjudicated_label=None,
                adjudication_reference=None,
            )
            for g in manifest["grammar"]
        ],
        human_review=dict.fromkeys(sorted(HUMAN_KEYS)),
    )
    corpus["corpus_digest"] = corpus_digest(corpus)
    return corpus


def _fields(value, expected):
    if type(value) is not dict or set(value) != expected:
        raise ValueError("Invalid strict schema fields")


def _reference(value):
    return isinstance(value, str) and bool(value.strip())


def _identifier(value, seen):
    if (
        not isinstance(value, str)
        or not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", value)
        or value in seen
    ):
        raise ValueError("Invalid or duplicate record ID")
    seen.add(value)


def _matrix(pairs):
    matrix = {ref: {pred: 0 for pred in LABELS} for ref in LABELS}
    for reference, prediction in pairs:
        matrix[reference][prediction] += 1
    categories = {}
    for c in CATEGORIES:
        support = sum(matrix[c].values())
        predicted = sum(row[c] for row in matrix.values())
        tp = matrix[c][c]
        categories[c] = dict(
            support=support,
            predicted_support=predicted,
            tp=tp,
            fp=predicted - tp,
            fn=support - tp,
            precision=tp / predicted if predicted else None,
            recall=tp / support if support else None,
        )
    return dict(confusion_matrix=matrix, categories=categories)


def _validate_census(corpus, policy):
    _fields(corpus, CENSUS_KEYS)
    manifest = census_manifest(policy)
    if (
        type(corpus["schema_version"]) is not int
        or corpus["schema_version"] != SCHEMA_VERSION
        or corpus["protocol_version"] != PROTOCOL_VERSION
        or corpus["protocol_digest"] != manifest["protocol_digest"]
        or corpus["purpose"] != "certification_census"
        or corpus["classifier_digest"] != manifest["classifier_digest"]
        or corpus["policy_digest"] != manifest["policy_digest"]
        or corpus["census_digest"] != digest(manifest)
        or not _reference(corpus["corpus_revision"])
    ):
        raise ValueError("Incompatible census identity")
    _fields(corpus["human_review"], HUMAN_KEYS)
    if any(
        v is not None and not _reference(v) for v in corpus["human_review"].values()
    ):
        raise ValueError("Invalid attestation declaration")
    records = corpus["records"]
    expected = {g["question"]: g["expected_category"] for g in manifest["grammar"]}
    if type(records) is not list or len(records) != len(expected):
        raise ValueError("Census must contain exactly G")
    ids, seen, pairs, disagreements = set(), set(), [], 0
    total_codepoints = 0
    for row in records:
        _fields(row, RECORD_KEYS)
        _identifier(row["id"], ids)
        question = row["question"]
        canonical_question(question)
        total_codepoints += len(question)
        if total_codepoints > MAX_CORPUS_CODEPOINTS:
            raise ValueError("Unsupported total census size")
        # Literal canonical membership makes wrappers irrelevant. No fuzzy,
        # presentation or near-duplicate heuristic participates in the census.
        if question not in expected or question in seen:
            raise ValueError("Outside G or duplicate canonical element")
        seen.add(question)
        if any(
            not isinstance(row[k], str) or row[k] not in LABELS
            for k in ("label_a", "label_b", "adjudicated_label")
        ):
            raise ValueError("Incomplete or incompatible human labels")
        if row["adjudication_reference"] is not None and not _reference(
            row["adjudication_reference"]
        ):
            raise ValueError("Invalid adjudication reference")
        disagreement = row["label_a"] != row["label_b"]
        if (
            disagreement or row["adjudicated_label"] != row["label_a"]
        ) and not _reference(row["adjudication_reference"]):
            raise ValueError("Disagreement requires recorded adjudication")
        disagreements += disagreement
        prediction = rules.classify_in_policy(question, policy)
        if prediction != expected[question]:
            raise ValueError("Classifier no longer matches expected grammar")
        pairs.append((row["adjudicated_label"], prediction))
    if seen != set(expected) or corpus["corpus_digest"] != corpus_digest(corpus):
        raise ValueError("Incomplete or changed frozen census")
    return pairs, disagreements


def evaluate_utility(samples, policy):
    """Descriptive utility only. Declared groups do not prove independence."""
    if type(samples) is dict:
        from .knowledge_gap_utility import evaluate_registered_utility

        return evaluate_registered_utility(samples, policy)
    unicode_policy()
    if type(samples) is not list or len(samples) > 100000:
        raise ValueError("Invalid utility records")
    ids, groups, pairs, predictions = set(), set(), [], []
    total = 0
    for row in samples:
        _fields(
            row, {"id", "question", "reference_label", "origin_group", "provenance"}
        )
        _identifier(row["id"], ids)
        canonical_question(row["question"])
        total += len(row["question"])
        if (
            total > MAX_CORPUS_CODEPOINTS
            or not _reference(row["origin_group"])
            or not _reference(row["provenance"])
            or not isinstance(row["reference_label"], str)
            or row["reference_label"] not in LABELS
        ):
            raise ValueError("Invalid utility origin group/provenance/label/size")
        groups.add(row["origin_group"])
        prediction = rules.classify_in_policy(row["question"], policy)
        predictions.append(prediction)
        pairs.append((row["reference_label"], prediction))
    return dict(
        purpose="utility",
        record_count=len(samples),
        declared_origin_groups=len(groups),
        independent_observations=None,
        independence_notice="Origin groups/provenance do not prove independent or representative sampling.",
        certification_contribution=0,
        blocking_status="NONBLOCKING_DESCRIPTIVE",
        provenance_status="UNREGISTERED_DESCRIPTIVE_OBSERVATIONS",
        abstention_rate=predictions.count("unknown") / len(predictions)
        if predictions
        else None,
        **_matrix(pairs),
    )


def evaluate_adversarial(samples, policy):
    """Executable controls may contain forbidden Unicode; never certification N."""
    if type(samples) is not list or len(samples) > 100000:
        raise ValueError("Invalid adversarial records")
    ids, failures, total = set(), 0, 0
    for row in samples:
        _fields(row, {"id", "question", "expected_label"})
        _identifier(row["id"], ids)
        if (
            not isinstance(row["question"], str)
            or not isinstance(row["expected_label"], str)
            or row["expected_label"] not in LABELS
        ):
            raise ValueError("Invalid adversarial control")
        total += len(row["question"])
        if total > MAX_CORPUS_CODEPOINTS:
            raise ValueError("Unsupported adversarial size")
        failures += (
            rules.classify_in_policy(row["question"], policy) != row["expected_label"]
        )
    return dict(
        purpose="adversarial",
        record_count=len(samples),
        failures=failures,
        certification_contribution=0,
    )


def evaluate_evidence(corpus, policy, *, utility=None, adversarial=None):
    """Compute the approved G criterion; human certification remains separate."""
    pairs, disagreements = _validate_census(corpus, policy)
    human = corpus["human_review"]
    agreement = kappa([(r["label_a"], r["label_b"]) for r in corpus["records"]], LABELS)
    errors = sum(ref != pred for ref, pred in pairs)
    result = dict(
        evidence_structure_valid=True,
        census_complete=True,
        census_count=len(pairs),
        adjudicated_errors=errors,
        technical_census_result="PASS" if errors == 0 else "FAIL",
        technical_acceptance_criterion="COMPLETE_NONEMPTY_G_AND_ZERO_ADJUDICATED_DISCREPANCIES",
        evaluation_text_policy=policy_metadata(),
        methodological_assumptions=dict(
            context_free_for_G=True,
            population="CANONICAL_EFFECTIVE_POSITIVE_GRAMMAR_ONLY",
            universal_semantic_safety_established=False,
            representative_real_world_performance_established=False,
        ),
        disagreements=disagreements,
        cohen_kappa_exact=str(agreement) if agreement is not None else None,
        cohen_kappa_blocking_status="DESCRIPTIVE_NONBLOCKING",
        attestation_declared=all(_reference(v) for v in human.values())
        and human["reviewer_a"] != human["reviewer_b"],
        attestation_verified=False,
        domain_approved=False,
        publication_authorized=False,
        certification_decision=CERTIFICATION_STATUS,
        production_utility_review_required=True,
        utility=evaluate_utility(utility, policy) if utility is not None else None,
        adversarial=evaluate_adversarial(adversarial, policy)
        if adversarial is not None
        else None,
        **_matrix(pairs),
    )
    return copy.deepcopy(
        dict(
            report_version=SCHEMA_VERSION,
            protocol_version=PROTOCOL_VERSION,
            protocol_digest=protocol_digest(),
            notice=NOTICE,
            census=corpus,
            utility=utility,
            adversarial=adversarial,
            technical_evaluation_result=result,
        )
    )


def load_evidence_json(source):
    """Strict JSON, including nested duplicate-key and nonfinite-number refusal."""
    if not isinstance(source, str) or len(source.encode("utf-8")) > 16_000_000:
        raise ValueError("Unsupported evidence size/representation")

    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate JSON evidence field")
            result[key] = value
        return result

    def invalid_constant(value):
        raise ValueError("Nonfinite JSON evidence number")

    return json.loads(
        source, object_pairs_hook=unique_object, parse_constant=invalid_constant
    )


def verify_technical_evidence(report, policy):
    """Integrity only: compare every reported result with independent recomputation.

    True does not mean zero errors, genuine human attestation, certification,
    domain approval or production authorization. Honest error reports are useful.
    """
    try:
        if isinstance(report, str):
            report = load_evidence_json(report)
        _fields(report, REPORT_KEYS)
        if (
            type(report["report_version"]) is not int
            or report["report_version"] != SCHEMA_VERSION
        ):
            return False
        recomputed = evaluate_evidence(
            report["census"],
            policy,
            utility=report["utility"],
            adversarial=report["adversarial"],
        )
        return canonical_json(report) == canonical_json(recomputed)
    except (
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        OverflowError,
        RecursionError,
    ):
        return False
