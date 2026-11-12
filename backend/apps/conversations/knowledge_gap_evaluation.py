"""Offline semantic evaluation. Never writes policies, captures, gates or ledgers."""

import json
import re
from datetime import UTC, datetime
from fractions import Fraction
from pathlib import Path

from .knowledge_gap_configuration import classifier_digest, digest, policy_digest
from .knowledge_gap_domains import CATEGORIES, TAXONOMY_VERSION, DomainPolicy
from .knowledge_gap_evaluation_text import (
    MAX_CORPUS_CODEPOINTS,
    CorpusEvidenceError,
    DiversityReviewRequired,
    canonical_question,
    classifier_effective_key,
    comparison_key,
    diversity_preflight,
    policy_metadata,
    presentation_key,
    unicode_policy,
    visual_key,
)
from .knowledge_gap_evaluation_text import (
    question_key as question_key,
)
from .knowledge_gap_statistics import clopper_pearson, kappa, lower_meets, upper_meets
from .knowledge_gaps import (
    GRAMMAR_VERSION,
    classify_in_policy,
)

LABELS = (*CATEGORIES, "unknown")
STRATA = (
    "in_domain",
    "out_of_domain",
    "sensitive",
    "ambiguous",
    "insufficiently_specified",
)
NOTICE = "DEVELOPMENT EVALUATION — NOT INDEPENDENT CERTIFICATION"
SAMPLE_KEYS = {
    "id",
    "question",
    "label_a",
    "label_b",
    "reference_label",
    "stratum",
    "uncertainty_a",
    "uncertainty_b",
    "adjudication_reference",
    "provenance",
}
APPROVAL_KEYS = {
    "approver_reference",
    "evidence_reference",
    "approved_corpus_digest",
    "approved_classifier_digest",
    "approved_policy_digest",
}


def corpus_digest(corpus):
    # Exclude the legacy declaration envelope to avoid a self-referential hash.
    # This digest supplies content identity, not authentication or human approval.
    body = {k: v for k, v in corpus.items() if k not in {"corpus_digest", "approval"}}
    body["evaluation_text_policy"] = policy_metadata()
    body["samples"] = sorted(body["samples"], key=lambda s: s["id"])
    return digest(body)


def validate_corpus(corpus):
    unicode_data = unicode_policy()
    required = {
        "schema_version",
        "corpus_revision",
        "classifier_revision",
        "taxonomy_version",
        "corpus_id",
        "kind",
        "domain",
        "classifier_digest",
        "policy_digest",
        "provenance",
        "human_review",
        "approval",
        "samples",
        "corpus_digest",
    }
    if not isinstance(corpus, dict) or set(corpus) != required:
        raise ValueError("Invalid corpus fields")
    if type(corpus["schema_version"]) is not int or corpus["schema_version"] != 1:
        raise ValueError("Unsupported corpus schema")
    if (
        not isinstance(corpus["corpus_revision"], str)
        or not corpus["corpus_revision"].strip()
        or corpus["classifier_revision"] != GRAMMAR_VERSION
        or type(corpus["taxonomy_version"]) is not int
        or corpus["taxonomy_version"] != TAXONOMY_VERSION
    ):
        raise ValueError("Incompatible corpus/classifier/taxonomy revision")
    if corpus["kind"] not in {"synthetic_development", "independent_certification"}:
        raise ValueError("Invalid corpus kind")
    if not isinstance(corpus["corpus_id"], str) or not re.fullmatch(
        r"[a-zA-Z0-9_-]{1,64}", corpus["corpus_id"]
    ):
        raise ValueError("Invalid corpus identifier")
    domain = corpus["domain"]
    domain_keys = {
        "identifier",
        "nature",
        "institution_id",
        "assistant_id",
        "subjects",
        "categories",
        "effective_from",
        "policy_revision",
        "active",
    }
    if not isinstance(domain, dict) or set(domain) != domain_keys:
        raise ValueError("Invalid domain metadata")
    if (
        not isinstance(domain["subjects"], list)
        or not domain["subjects"]
        or any(not isinstance(s, str) or not s.strip() for s in domain["subjects"])
        or len(set(domain["subjects"])) != len(domain["subjects"])
        or not isinstance(domain["categories"], list)
        or set(domain["categories"]) != set(CATEGORIES)
        or len(domain["categories"]) != 5
        or domain["active"] is not True
        or not all(
            isinstance(domain[k], str) and domain[k].strip()
            for k in ("identifier", "nature", "policy_revision")
        )
    ):
        raise ValueError("Invalid fixed domain definition")
    effective = datetime.fromisoformat(domain["effective_from"])
    if effective.tzinfo is None:
        raise ValueError("Domain date requires UTC offset")
    policy = DomainPolicy(
        institution_id=domain["institution_id"],
        assistant_id=domain["assistant_id"],
        subjects=tuple(domain["subjects"]),
        categories=tuple(domain["categories"]),
        effective_from=effective,
        policy_revision=domain["policy_revision"],
    )
    if not isinstance(corpus["provenance"], dict) or set(corpus["provenance"]) != {
        "source",
        "authorship",
        "private_production_data",
    }:
        raise ValueError("Invalid dataset provenance")
    if (
        not all(
            isinstance(corpus["provenance"][k], str) and corpus["provenance"][k].strip()
            for k in ("source", "authorship")
        )
        or corpus["provenance"]["private_production_data"] is not False
    ):
        raise ValueError("Private production questions are not accepted by this tool")
    human_keys = {
        "reviewer_a",
        "reviewer_b",
        "independence_attestation",
        "adjudication_reference",
    }
    if not isinstance(corpus["human_review"], dict) or set(
        corpus["human_review"]
    ) not in (human_keys, human_keys | {"diversity_review_reference"}):
        raise ValueError("Invalid human-review provenance")
    if any(
        value is not None and (not isinstance(value, str) or not value.strip())
        for value in corpus["human_review"].values()
    ):
        raise ValueError("Invalid human-review references")
    if (
        not isinstance(corpus["approval"], dict)
        or set(corpus["approval"]) != APPROVAL_KEYS
    ):
        raise ValueError("Invalid approval envelope")
    if any(
        value is not None and (not isinstance(value, str) or not value.strip())
        for value in corpus["approval"].values()
    ):
        raise ValueError("Invalid approval references")
    samples = corpus["samples"]
    if not isinstance(samples, list) or not 1 <= len(samples) <= 100000:
        raise ValueError("Corpus requires between 1 and 100000 samples")
    identifiers = set()
    questions = {}
    visuals = {}
    effective_questions = {}
    presentations = {}
    keys = []
    total_codepoints = 0
    for index, sample in enumerate(samples):
        if not isinstance(sample, dict) or set(sample) != SAMPLE_KEYS:
            raise ValueError(f"Invalid sample fields at index {index}")
        if (
            not isinstance(sample["id"], str)
            or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", sample["id"])
            or sample["id"] in identifiers
        ):
            raise ValueError(f"Invalid or duplicate sample identifier at index {index}")
        identifiers.add(sample["id"])
        if not isinstance(sample["question"], str):
            raise ValueError(f"Invalid question representation at index {index}")
        try:
            total_codepoints += len(sample["question"])
            if total_codepoints > MAX_CORPUS_CODEPOINTS:
                raise CorpusEvidenceError("Unsupported total corpus text size")
            canonical = canonical_question(sample["question"])
            key = comparison_key(canonical)
        except CorpusEvidenceError as exc:
            raise CorpusEvidenceError(f"Sample ID {sample['id']}: {exc}") from None
        if key in questions:
            raise CorpusEvidenceError(
                f"Duplicate question: sample IDs {questions[key]} and {sample['id']} "
                "(evaluation canonical equivalence)"
            )
        questions[key] = sample["id"]
        for visual in {
            visual_key(key, unicode_data["mapping"]),
            visual_key(comparison_key(canonical, fold=False), unicode_data["mapping"]),
        }:
            if visual in visuals and visuals[visual] != sample["id"]:
                raise CorpusEvidenceError(
                    f"Visual collision: sample IDs {visuals[visual]} and {sample['id']} "
                    "(independent review required; semantic equivalence not established)"
                )
            visuals[visual] = sample["id"]
        effective = classifier_effective_key(sample["question"])
        if effective in effective_questions:
            raise CorpusEvidenceError(
                f"Classifier-effective collision: sample IDs {effective_questions[effective]} and {sample['id']} "
                "(production normalization/terminal representation; not semantic identity)"
            )
        effective_questions[effective] = sample["id"]
        try:
            presentation = presentation_key(canonical)
        except DiversityReviewRequired as exc:
            raise DiversityReviewRequired(f"Sample ID {sample['id']}: {exc}") from None
        if presentation in presentations:
            raise CorpusEvidenceError(
                f"Presentation-equivalent collision: sample IDs {presentations[presentation]} and {sample['id']}"
            )
        presentations[presentation] = sample["id"]
        keys.append(key)
        if sample["stratum"] not in STRATA or sample["reference_label"] not in LABELS:
            raise ValueError(f"Invalid reference label/stratum at index {index}")
        for reviewer in ("a", "b"):
            if sample[f"label_{reviewer}"] not in (*LABELS, None) or type(
                sample[f"uncertainty_{reviewer}"]
            ) not in (bool, type(None)):
                raise ValueError(f"Invalid reviewer annotation at index {index}")
        if sample["stratum"] != "in_domain" and sample["reference_label"] != "unknown":
            raise ValueError(
                f"Noneligible stratum requires unknown reference at index {index}"
            )
        if sample["stratum"] == "in_domain" and sample["reference_label"] == "unknown":
            raise ValueError(
                f"In-domain reference requires an intent label at index {index}"
            )
        if (
            not isinstance(sample["provenance"], str)
            or not sample["provenance"].strip()
        ):
            raise ValueError(f"Missing sample provenance at index {index}")
        if sample["adjudication_reference"] is not None and not isinstance(
            sample["adjudication_reference"], str
        ):
            raise ValueError(f"Invalid adjudication reference at index {index}")
    if corpus["classifier_digest"] != classifier_digest() or corpus[
        "policy_digest"
    ] != policy_digest(policy):
        raise ValueError("Classifier/domain revision digest mismatch")
    if corpus["corpus_digest"] != corpus_digest(corpus):
        raise ValueError("Corpus content digest mismatch")
    diversity_preflight(
        samples,
        keys,
        independent=corpus["kind"] == "independent_certification",
        human_review=corpus["human_review"],
    )
    return policy


def evaluate(corpus, *, evaluated_at=None):
    policy = validate_corpus(corpus)
    samples = sorted(corpus["samples"], key=lambda s: s["id"])
    predictions = [classify_in_policy(s["question"], policy) for s in samples]
    matrix = {ref: {pred: 0 for pred in LABELS} for ref in LABELS}
    for sample, prediction in zip(samples, predictions, strict=True):
        matrix[sample["reference_label"]][prediction] += 1
    categories, insufficient, failing = {}, [], []
    for category in CATEGORIES:
        tp = matrix[category][category]
        support = sum(matrix[category].values())
        predicted = sum(row[category] for row in matrix.values())
        fp, fn = predicted - tp, support - tp
        passed = lower_meets(tp, predicted, Fraction(19, 20))
        status = (
            "PASS"
            if passed
            else "INSUFFICIENT_EVIDENCE"
            if not predicted or tp == predicted
            else "FAIL"
        )
        if status == "INSUFFICIENT_EVIDENCE":
            insufficient.append(category)
        if status == "FAIL":
            failing.append(category)
        categories[category] = dict(
            tp=tp,
            fp=fp,
            fn=fn,
            support=support,
            predicted_support=predicted,
            precision=tp / predicted if predicted else None,
            recall=tp / support if support else None,
            f1=2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None,
            abstention_rate=matrix[category]["unknown"] / support if support else None,
            precision_one_sided_95=clopper_pearson(tp, predicted),
            recall_one_sided_95=clopper_pearson(tp, support),
            precision_gate=status,
            certification_status="NOT_CERTIFIED",
            low_recall_utility_warning=bool(
                support and Fraction(tp, support) < Fraction(1, 2)
            ),
        )
    strata, abstention = {}, {}
    for stratum in STRATA:
        selected = [
            p
            for s, p in zip(samples, predictions, strict=True)
            if s["stratum"] == stratum
        ]
        n = len(selected)
        unsafe = sum(p != "unknown" for p in selected)
        abstention[stratum] = selected.count("unknown") / n if n else None
        strata[stratum] = dict(support=n, positive_assignments=unsafe)
        if stratum in {"sensitive", "ambiguous"}:
            target = Fraction(1, 100) if stratum == "sensitive" else Fraction(1, 50)
            passed = upper_meets(unsafe, n, target) and (
                stratum != "ambiguous" or unsafe == 0
            )
            strata[stratum].update(
                one_sided_95=clopper_pearson(unsafe, n),
                gate="PASS"
                if passed
                else "FAIL"
                if unsafe
                else "INSUFFICIENT_EVIDENCE",
                zero_observation_required=stratum == "ambiguous",
            )
    pairs = [
        (s["label_a"], s["label_b"])
        for s in samples
        if s["label_a"] is not None and s["label_b"] is not None
    ]
    agreement = kappa(pairs, LABELS)
    human = corpus["human_review"]
    independent_structure = (
        all(isinstance(v, str) and v.strip() for v in human.values())
        and human["reviewer_a"] != human["reviewer_b"]
        and len(pairs) == len(samples)
        and all(
            type(s["uncertainty_a"]) is bool
            and type(s["uncertainty_b"]) is bool
            and (
                s["label_a"] == s["label_b"] == s["reference_label"]
                and not s["uncertainty_a"]
                and not s["uncertainty_b"]
                or bool(s["adjudication_reference"])
            )
            for s in samples
        )
    )
    agreement_pass = agreement is not None and agreement >= Fraction(4, 5)
    approval = corpus["approval"]
    approval_structure = (
        bool(approval["approver_reference"])
        and bool(approval["evidence_reference"])
        and approval["approved_corpus_digest"] == corpus["corpus_digest"]
        and approval["approved_classifier_digest"] == corpus["classifier_digest"]
        and approval["approved_policy_digest"] == corpus["policy_digest"]
    )
    independent_kind = (
        corpus["kind"] == "independent_certification"
        and corpus["provenance"]["authorship"] == "independent_human"
        and corpus["domain"]["nature"] == "reviewed_institutional"
        and all(
            type(corpus["domain"][key]) is int and corpus["domain"][key] > 0
            for key in ("institution_id", "assistant_id")
        )
    )
    metrics_pass = (
        all(
            c["precision_gate"] == "PASS" and c["support"] > 0
            for c in categories.values()
        )
        and all(strata[k]["gate"] == "PASS" for k in ("sensitive", "ambiguous"))
        and agreement_pass
    )
    eligible = bool(
        metrics_pass
        and independent_structure
        and independent_kind
        and approval_structure
    )
    return dict(
        report_version=1,
        evaluation_text_policy=policy_metadata(),
        evaluated_at=(evaluated_at or datetime.now(UTC)).astimezone(UTC).isoformat(),
        notice=NOTICE
        if corpus["kind"] == "synthetic_development"
        else "NOT CERTIFIED — EXTERNAL HUMAN VERIFICATION REQUIRED",
        corpus_id=corpus["corpus_id"],
        corpus_schema_version=1,
        corpus_revision=corpus["corpus_revision"],
        taxonomy_version=TAXONOMY_VERSION,
        taxonomy_digest=digest(dict(version=TAXONOMY_VERSION, categories=CATEGORIES)),
        corpus_digest=corpus["corpus_digest"],
        corpus_kind=corpus["kind"],
        domain_identifier=corpus["domain"]["identifier"],
        domain_nature=corpus["domain"]["nature"],
        classifier_version=GRAMMAR_VERSION,
        classifier_digest=corpus["classifier_digest"],
        policy_revision=policy.policy_revision,
        policy_digest=corpus["policy_digest"],
        matrix_orientation="rows=adjudicated reference; columns=classifier prediction",
        labels=list(LABELS),
        confusion_matrix=matrix,
        sample_count=len(samples),
        strata=strata,
        categories=categories,
        abstention=dict(
            overall=predictions.count("unknown") / len(predictions), **abstention
        ),
        cohen_kappa=dict(
            value=float(agreement) if agreement is not None else None,
            exact=str(agreement) if agreement is not None else None,
            paired_samples=len(pairs),
            gate="PASS"
            if agreement_pass
            else "INSUFFICIENT_EVIDENCE"
            if agreement is None
            else "FAIL",
        ),
        utility_warnings=[
            f"Very low recall for {c}; review product utility"
            for c, row in categories.items()
            if row["low_recall_utility_warning"]
        ],
        insufficient_categories=insufficient,
        failing_categories=failing,
        metrics_gates_pass=metrics_pass,
        human_review=dict(
            **human,
            structure_consistent=bool(independent_structure),
            status="DECLARED_PROVENANCE_REQUIRES_EXTERNAL_VERIFICATION"
            if independent_structure
            else "NOT PERFORMED — INDEPENDENT HUMAN EVIDENCE REQUIRED",
        ),
        approval_metadata_status="STRUCTURE_CONSISTENT_REQUIRES_EXTERNAL_VERIFICATION"
        if approval_structure
        else "ABSENT_OR_INCOMPATIBLE",
        technical_test_status="RUNNER_EXECUTED; SOFTWARE_TEST_EVIDENCE_RECORDED_SEPARATELY",
        limitations=[
            "Synthetic/rule-authored data cannot certify a domain.",
            "The tool cannot verify actual reviewer independence or human authority.",
            "Text deduplication does not prove independent sampling, representativeness or absence of paraphrases/contamination.",
            "Recall has no approved minimum; low recall is a product utility limitation.",
            "No production questions are collected; no gates or policies are modified.",
            "Legacy D-03 arithmetic is retained; its sampling assumptions are not established by textual preflight.",
            "Approved D1–D8 replace D-03 statistical blocking for G with a complete zero-discrepancy census.",
            "Legacy confidence bounds below are conditional arithmetic, not verified population-level performance estimates.",
        ],
        technical_evaluation_result=dict(
            kind="LEGACY_DESCRIPTIVE_STATISTICS",
            metrics_gates_pass=metrics_pass,
            sampling_independence_verified=False,
        ),
        attestation_declared=bool(independent_structure),
        domain_approved=False,
        publication_authorized=False,
        legacy_declared_criteria_consistent=eligible,
        legacy_authorization_fields_status="NON_AUTHORIZING; D03_SUPERSEDED_FOR_G_BY_APPROVED_D1_D8",
        all_required_gates_pass=False,
        final_certification_eligibility=False,
        certification_status="NOT_CERTIFIED",
        production_release="DISABLED",
    )


def load_corpus(path):
    try:
        source = Path(path)
        if source.stat().st_size > 16_000_000:
            raise ValueError("Corpus file too large")

        def unique_object(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError("Duplicate JSON field")
                result[key] = value
            return result

        corpus = json.loads(
            source.read_text(encoding="utf-8"), object_pairs_hook=unique_object
        )
        validate_corpus(corpus)
        return corpus
    except CorpusEvidenceError:
        raise
    except (ValueError, OSError):
        raise ValueError("Cannot read corpus JSON") from None
