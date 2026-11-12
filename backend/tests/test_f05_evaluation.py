"""Statistical routine/corpus correctness; no real semantic certification."""

import copy
import json
from datetime import UTC, datetime
from decimal import Decimal, localcontext
from fractions import Fraction
from io import StringIO

import pytest
from apps.conversations.knowledge_gap_evaluation import (
    LABELS,
    NOTICE,
    corpus_digest,
    evaluate,
    validate_corpus,
)
from apps.conversations.knowledge_gap_statistics import (
    binomial_cdf_exact,
    clopper_pearson,
    kappa,
    lower_meets,
    upper_meets,
)
from django.core.management import call_command
from django.core.management.base import CommandError

from .f05_pilot import build_pilot


@pytest.mark.parametrize("n", [1, 2, 10, 59, 149, 299, 1000])
def test_cp_boundary_analytic_and_exact_thresholds(n):
    with localcontext() as ctx:
        ctx.prec = 55
        root = (Decimal(1) / 20) ** (Decimal(1) / n)
        assert abs(Decimal(clopper_pearson(n, n)["lower"]) - root) < Decimal("1e-48")
        assert abs(Decimal(clopper_pearson(0, n)["upper"]) - (1 - root)) < Decimal(
            "1e-48"
        )
    assert lower_meets(n, n, Fraction(19, 20)) == (n >= 59)
    assert upper_meets(0, n, Fraction(1, 100)) == (n >= 299)
    assert upper_meets(0, n, Fraction(1, 50)) == (n >= 149)
    assert clopper_pearson(0, 0) == {"lower": None, "upper": None}


@pytest.mark.parametrize(
    "k,n", [(1, 2), (2, 5), (5, 10), (8, 10), (50, 100), (95, 100)]
)
def test_cp_inverse_finite_binomial_probabilities(k, n):
    bounds = clopper_pearson(k, n)
    # Independent finite polynomial check at the reported inverses.
    from math import comb

    with localcontext() as ctx:
        ctx.prec = 60
        low, high = Decimal(bounds["lower"]), Decimal(bounds["upper"])
        lower_tail = sum(
            Decimal(comb(n, j)) * low**j * (1 - low) ** (n - j) for j in range(k, n + 1)
        )
        upper_tail = sum(
            Decimal(comb(n, j)) * high**j * (1 - high) ** (n - j) for j in range(k + 1)
        )
        assert abs(lower_tail - Decimal(".05")) < Decimal("1e-45")
        assert abs(upper_tail - Decimal(".05")) < Decimal("1e-45")
    assert binomial_cdf_exact(k, n, Fraction(1, 2)) == Fraction(
        sum(comb(n, j) for j in range(k + 1)), 2**n
    )


def test_kappa_uses_independent_labels_and_degenerate_cases():
    assert kappa([], LABELS) is None
    assert kappa([("unknown", "unknown")] * 10, LABELS) is None
    assert kappa([("deadlines", "deadlines"), ("unknown", "unknown")], LABELS) == 1
    assert kappa([("deadlines", "unknown"), ("unknown", "deadlines")], LABELS) == -1
    assert kappa(
        [("deadlines", "deadlines")] * 4
        + [("unknown", "unknown")] * 4
        + [("deadlines", "unknown"), ("unknown", "deadlines")],
        LABELS,
    ) == Fraction(3, 5)


def test_development_pilot_is_reproducible_and_never_certified():
    corpus = build_pilot()
    original = copy.deepcopy(corpus)
    report = evaluate(corpus, evaluated_at=datetime(2026, 11, 6, tzinfo=UTC))
    assert corpus == original
    assert report["notice"] == NOTICE
    assert report["certification_status"] == "NOT_CERTIFIED"
    assert not report["final_certification_eligibility"]
    assert report["cohen_kappa"]["value"] is None
    assert report["human_review"]["status"].startswith("NOT PERFORMED")
    assert report["approval_metadata_status"] == "ABSENT_OR_INCOMPATIBLE"
    assert list(report["confusion_matrix"]) == list(LABELS)
    assert all(list(row) == list(LABELS) for row in report["confusion_matrix"].values())
    assert sum(sum(row.values()) for row in report["confusion_matrix"].values()) == len(
        corpus["samples"]
    )
    assert report["failing_categories"] == []
    assert report["insufficient_categories"] == list(LABELS[:-1])
    assert all(
        c["precision"] == c["recall"] == c["f1"] == 1
        for c in report["categories"].values()
    )
    assert report["strata"]["sensitive"]["gate"] == "INSUFFICIENT_EVIDENCE"
    assert report["strata"]["ambiguous"]["gate"] == "INSUFFICIENT_EVIDENCE"
    shuffled = copy.deepcopy(corpus)
    shuffled["samples"].reverse()
    assert corpus_digest(shuffled) == corpus_digest(corpus)
    assert evaluate(shuffled, evaluated_at=datetime(2026, 11, 6, tzinfo=UTC)) == report


@pytest.mark.parametrize(
    "defect",
    [
        "duplicate",
        "missing",
        "version",
        "digest",
        "label",
        "private",
        "human",
        "unsafe_reference",
    ],
)
def test_corpus_rejects_malformed_or_incompatible_data(defect):
    corpus = build_pilot()
    if defect == "duplicate":
        corpus["samples"].append(copy.deepcopy(corpus["samples"][0]))
    elif defect == "missing":
        del corpus["samples"][0]["provenance"]
    elif defect == "version":
        corpus["schema_version"] = 2
    elif defect == "digest":
        corpus["classifier_digest"] = "0" * 64
    elif defect == "label":
        corpus["samples"][0]["reference_label"] = "unapproved"
    elif defect == "private":
        corpus["provenance"]["private_production_data"] = True
    elif defect == "human":
        del corpus["human_review"]["reviewer_b"]
    else:
        sample = next(s for s in corpus["samples"] if s["stratum"] == "sensitive")
        sample["reference_label"] = "deadlines"
    with pytest.raises(ValueError):
        validate_corpus(corpus)


def test_missing_support_metrics_are_unavailable():
    corpus = build_pilot()
    corpus["samples"] = [
        s for s in corpus["samples"] if s["stratum"] == "out_of_domain"
    ]
    corpus["corpus_digest"] = corpus_digest(corpus)
    report = evaluate(corpus)
    for row in report["categories"].values():
        assert row["precision"] is None and row["recall"] is None and row["f1"] is None
        assert row["precision_one_sided_95"] == dict(lower=None, upper=None)


def test_offline_cli_no_database_or_approval_side_effects(tmp_path, monkeypatch):
    from apps.conversations import knowledge_gap_domains as domains

    source, output = tmp_path / "corpus.json", tmp_path / "report.json"
    source.write_text(json.dumps(build_pilot()), encoding="utf-8")
    before = domains.DOMAIN_POLICIES
    text = StringIO()
    call_command(
        "evaluate_knowledge_gaps",
        corpus=str(source),
        output=str(output),
        evaluated_at="2026-11-06T00:00:00+00:00",
        stdout=text,
    )
    result = json.loads(output.read_text(encoding="utf-8"))
    assert NOTICE in text.getvalue()
    assert result["production_release"] == "DISABLED"
    assert domains.DOMAIN_POLICIES == before == ()
    source.write_text("{}", encoding="utf-8")
    with pytest.raises(CommandError):
        call_command(
            "evaluate_knowledge_gaps",
            corpus=str(source),
            output=str(output),
            stdout=text,
        )


def test_passing_synthetic_metrics_still_cannot_certify(monkeypatch):
    from .test_f05_review_evaluation import isolate_arithmetic_diversity

    isolate_arithmetic_diversity(monkeypatch)
    from .f05_fixtures import numerical_gate_corpus

    corpus = numerical_gate_corpus()
    report = evaluate(corpus)
    assert report["metrics_gates_pass"] is True
    assert report["cohen_kappa"]["exact"] == "1"
    assert report["final_certification_eligibility"] is False
    assert report["certification_status"] == "NOT_CERTIFIED"
    assert report["notice"] == NOTICE


def test_ambiguity_zero_observation_rule_is_stricter_than_binomial_rate(monkeypatch):
    from .test_f05_review_evaluation import isolate_arithmetic_diversity

    isolate_arithmetic_diversity(monkeypatch)
    assert upper_meets(1, 1000, Fraction(1, 50))
    corpus = build_pilot()
    source = next(s for s in corpus["samples"] if s["stratum"] == "ambiguous")
    corpus["samples"] = [copy.deepcopy(source) for _ in range(1000)]
    for index, sample in enumerate(corpus["samples"]):
        sample["id"] = f"unit_{index}"
        sample["question"] += f" Controle sintético distinto {index}."
    corpus["samples"][0]["question"] = (
        "qual e o prazo para a entrega de documentos administrativos?"
    )
    corpus["corpus_digest"] = corpus_digest(corpus)
    report = evaluate(corpus)
    assert report["strata"]["ambiguous"]["positive_assignments"] == 1
    assert report["strata"]["ambiguous"]["gate"] == "FAIL"
