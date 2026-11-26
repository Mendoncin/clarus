"""D.2: complete-result/CLI eligibility invariants and isolated mutation probes."""

import copy
import io
import json

import pytest
from apps.documents.evaluation import comparison as cm
from apps.documents.evaluation.comparison_io import envelope, validate_comparison
from django.core.management import call_command

from .test_evaluation_phase_d import metric, mutate_document, selected_metric
from .test_evaluation_phase_d1 import generation_signals, paired

COUNTS = [(1, 1), (2, 3), (3, 2), (3, 3)]
GENERATION_TYPES = ("generation", "prompt", "end_to_end")
GENERATION_DIMENSIONS = {"groundedness", "answerability"}


def experiment(
    kind="generation",
    counts=(3, 3),
    *,
    contradiction=False,
    provenance="valid",
    polarity="worse",
):
    b, c = paired(kind)
    if kind == "prompt":
        c["pipeline"]["max_output_tokens"] = b["pipeline"]["max_output_tokens"]
        c["pipeline"]["grounding_reminder_digest"] = "f" * 64
    elif kind == "end_to_end":
        c["pipeline"]["top_k"] = 6
    if contradiction:
        if kind == "end_to_end":
            # The actual contract allows all observed groups for end_to_end.
            # No contradictory declaration can be fabricated for this category.
            raise ValueError("end_to_end has no disallowed experimental group")
        c["pipeline"]["top_k" if kind != "retrieval" else "max_output_tokens"] = (
            7 if kind != "retrieval" else 2048
        )
    generation_signals(b, polarity == "better")
    generation_signals(c, polarity == "worse")
    if polarity != "unchanged":
        for r, hit in ((b, polarity == "worse"), (c, polarity == "better")):
            m = r["cases"][0]["evaluation"]["retrieval"]["metrics"]
            m["hit_at_5"] = metric(hit, numerator=3 if hit else 0, denominator=3)
            m["required_coverage_at_ctx"] = metric(
                1.0 if hit else 0.0, numerator=3 if hit else 0, denominator=3
            )
            m["full_coverage_at_ctx"] = metric(
                hit, numerator=3 if hit else 0, denominator=3
            )
    if provenance == "invalid":
        mutate_document(c, "sha256", "e" * 64)
    elif provenance == "unverified":
        c["code"]["commit"] = "f" * 40
    sides = []
    for template, count, label in ((b, counts[0], "b"), (c, counts[1], "c")):
        side = []
        for i in range(count):
            r = copy.deepcopy(template)
            r["run_id"] = f"{label}-{i}"
            side.append(r)
        sides.append(side)
    return sides


def generation_metrics(a):
    return [
        m
        for m in a["metrics"]
        if m["dimension"] in GENERATION_DIMENSIONS and m["delta"]
    ]


def assert_generation_suppressed(a, reason):
    assert not any(
        r["dimension"] in GENERATION_DIMENSIONS for r in a["regression_candidates"]
    ), "ineligible generation T10 candidate"
    assert not any(
        r["dimension"] in GENERATION_DIMENSIONS for r in a["improvements"]
    ), "ineligible generation improvement"
    metrics = generation_metrics(a)
    assert metrics, "probe must preserve observed generation deltas"
    for m in metrics:
        assert m["delta"] in {-1, 1}
        assert m["direction"] == "observed_change", "aggregate bypass"
        assert m["interpretation"] == "noncausal_observation_only"
        for case in m["cases"]:
            assert case["direction"] == "observed_change", "per-case bypass"
        eligibility = m["interpretation_eligibility"]
        assert not eligibility["allowed"]
        assert reason in eligibility["reasons"]
    assert a["conclusion"]["status"] == "inconclusive"


PROBES = [
    ("generation", (1, 1), False),
    ("generation", (2, 3), False),
    ("generation", (3, 2), False),
    ("prompt", (1, 1), False),
    ("end_to_end", (1, 1), False),
    ("generation", (1, 1), True),
    ("generation", (3, 3), True),
]


@pytest.mark.parametrize("kind,counts,contradiction", PROBES)
@pytest.mark.parametrize("polarity", ["worse", "better"])
def test_independent_reproductions_pure(kind, counts, contradiction, polarity):
    b, c = experiment(kind, counts, contradiction=contradiction, polarity=polarity)
    a = cm.compare_runs(b, c, change_type=kind)["analysis"]
    reason = (
        "experimental_declaration_contradiction"
        if contradiction
        else "insufficient_independent_repetitions"
    )
    assert reason in a["conclusion"]["blocking_conditions"]
    assert_generation_suppressed(a, reason)


@pytest.mark.parametrize("kind,counts,contradiction", PROBES)
@pytest.mark.parametrize("polarity", ["worse", "better"])
def test_independent_reproductions_real_cli(
    tmp_path, settings, kind, counts, contradiction, polarity
):
    settings.MEDIA_ROOT = tmp_path / "media"
    b, c = experiment(kind, counts, contradiction=contradiction, polarity=polarity)
    args = ["compare", "--change-type", kind]
    for flag, side in (("--baseline", b), ("--candidate", c)):
        for r in side:
            path = tmp_path / (r["run_id"] + ".json")
            path.write_text(json.dumps(r))
            args.extend([flag, str(path)])
    output = tmp_path / "comparison.json"
    args.extend(["--output", str(output)])
    stdout = io.StringIO()
    call_command("evaluate_rag", *args, stdout=stdout)
    report = json.loads(output.read_text())
    validate_comparison(report)
    a = report["analysis"]
    reason = (
        "experimental_declaration_contradiction"
        if contradiction
        else "insufficient_independent_repetitions"
    )
    assert_generation_suppressed(a, reason)
    assert json.loads(stdout.getvalue())["conclusion"] == a["conclusion"]["status"]
    assert "DO-NOT-EXPORT" not in output.read_text()


@pytest.mark.parametrize("kind", GENERATION_TYPES)
@pytest.mark.parametrize("polarity", ["worse", "better", "unchanged"])
def test_3_plus_3_positive_controls(kind, polarity):
    b, c = experiment(kind, polarity=polarity)
    a = cm.compare_runs(b, c, change_type=kind)["analysis"]
    assert a["comparability"]["status"] in {"VALID_CONTROLLED", "VALID_END_TO_END"}
    assert not a["conclusion"]["blocking_conditions"]
    for m in generation_metrics(a):
        assert m["direction"] == ("unfavorable" if polarity == "worse" else "favorable")
    candidates = [
        r for r in a["regression_candidates"] if r["dimension"] in GENERATION_DIMENSIONS
    ]
    improvements = [
        r for r in a["improvements"] if r["dimension"] in GENERATION_DIMENSIONS
    ]
    assert bool(candidates) == (polarity == "worse")
    assert bool(improvements) == (polarity == "better")
    assert all(
        r["severity"] is None and r["review_status"] == "pending" for r in candidates
    )
    assert a["conclusion"]["confirmed_regressions"] == []


def test_dirty_guard_independent_clean_control():
    b, c = experiment()
    clean = cm.compare_runs(b, c, change_type="generation")["analysis"]
    assert clean["comparability"]["status"] == "VALID_CONTROLLED"
    assert not clean["conclusion"]["blocking_conditions"]
    c[0]["code"]["dirty"] = True
    dirty = cm.compare_runs(b, c, change_type="generation")["analysis"]
    assert dirty["comparability"]["evaluator_compatibility"]["status"] == "unverified"
    assert dirty["comparability"]["status"] == "UNVERIFIED"
    assert dirty["conclusion"]["status"] == "inconclusive"
    assert generation_metrics(dirty)


# end_to_end permits every observed group in the current contract; an artificial
# contradiction for it would invent a product rule. Every representable pair is
# exercised through the full comparator, not just the policy function.
CONDITIONS = [(kind, False) for kind in cm.CHANGE_TYPES] + [
    (kind, True) for kind in cm.CHANGE_TYPES if kind != "end_to_end"
]


@pytest.mark.parametrize("kind,contradiction", CONDITIONS)
@pytest.mark.parametrize("counts", COUNTS)
@pytest.mark.parametrize("provenance", ["valid", "invalid", "unverified"])
@pytest.mark.parametrize("polarity", ["worse", "better", "unchanged"])
def test_full_eligibility_matrix(kind, contradiction, counts, provenance, polarity):
    result = matrix_result(kind, contradiction, counts, provenance, polarity)
    a = result["analysis"]
    base_allowed = provenance == "valid" and kind != "ingestion"
    generation_allowed = (
        base_allowed
        and kind in GENERATION_TYPES
        and not contradiction
        and min(counts) >= 3
    )
    canary = next(m for m in a["metrics"] if m["metric"].startswith("canaries:"))
    selected = [
        selected_metric(a),
        selected_metric(a, "required_coverage_at_ctx"),
        canary,
        selected_metric(a, "undue_refusal"),
        selected_metric(a, "doc_precision"),
        selected_metric(a, "latency_seconds"),
    ]
    for m in selected:
        expected = (
            base_allowed
            if m["dimension"] in {"retrieval", "context"}
            else generation_allowed
        )
        decision = m["interpretation_eligibility"]
        assert decision["allowed"] is expected
        assert decision["actual_baseline_runs"] == counts[0]
        assert decision["actual_candidate_runs"] == counts[1]
        assert decision["required_baseline_runs"] == (
            1
            if m["dimension"] in {"retrieval", "context"}
            else a["repetitions"]["required_per_side"]
        )
        assert bool(decision["reasons"]) is not expected
        assert m["case_count"] == 1 and m["delta"] is not None
        assert len(m["baseline"]["values"]) == counts[0]
        assert len(m["candidate"]["values"]) == counts[1]
        expected_direction = (
            "unchanged"
            if polarity == "unchanged"
            else ("unfavorable" if polarity == "worse" else "favorable")
            if expected
            else "observed_change"
        )
        assert m["direction"] == expected_direction
        assert m["cases"][0]["direction"] == expected_direction
        assert m["cases"][0]["interpretation_eligibility"] == decision
        assert m["interpretation"] == (
            "deterministic_descriptive_only"
            if expected
            else "noncausal_observation_only"
        )
        flagged = [r for r in a["regression_candidates"] if r["metric"] == m["metric"]]
        improved = [r for r in a["improvements"] if r["metric"] == m["metric"]]
        assert bool(flagged) == (expected and polarity == "worse")
        assert bool(improved) == (expected and polarity == "better")
        if not expected:
            expected_reasons = set()
            if provenance == "invalid":
                expected_reasons.add("source_documents_changed")
            if provenance == "unverified":
                expected_reasons.add("evaluator_compatibility_unverified")
            if kind == "ingestion":
                expected_reasons.add("anchor_revalidation_unverifiable_in_run_1")
            if m["dimension"] not in {"retrieval", "context"}:
                if kind in cm.FOCUSED_CHANGE_TYPES:
                    expected_reasons.add("noncausal_observation_only")
                if contradiction:
                    expected_reasons.add("experimental_declaration_contradiction")
                if a["repetitions"]["required_per_side"] == 3 and min(counts) < 3:
                    expected_reasons.add("insufficient_independent_repetitions")
            assert expected_reasons <= set(decision["reasons"])
    assert a["conclusion"]["quality_approval"] is None
    assert a["conclusion"]["confirmed_regressions"] == []
    should_block = (
        not base_allowed
        or contradiction
        or (kind in GENERATION_TYPES and min(counts) < 3)
    )
    assert a["conclusion"]["status"] == (
        "inconclusive" if should_block else "descriptive_only"
    )
    assert "DO-NOT-EXPORT" not in json.dumps(result)
    validate_comparison(json.loads(json.dumps(envelope(result))))


@pytest.mark.parametrize("counts", COUNTS)
@pytest.mark.parametrize("kind", GENERATION_TYPES)
def test_limited_policy_boundary_without_fabricating_run_evidence(kind, counts):
    b, c = experiment(kind, counts)
    technical = cm.comparability(b + c, kind)
    assert technical["status"] in {"VALID_CONTROLLED", "VALID_END_TO_END"}
    # A supplied policy-boundary descriptor only. run/1 cannot attest LIMITED;
    # no comparator classification or report is fabricated by this unit probe.
    technical["status"] = "LIMITED"
    decision = cm.metric_interpretation_allowed(
        kind,
        "groundedness",
        technical,
        baseline_runs=counts[0],
        candidate_runs=counts[1],
        required_runs=3,
        blocking_conditions=[],
    )
    assert decision["allowed"] == (min(counts) >= 3)
    assert decision["reasons"] == (
        [] if min(counts) >= 3 else ["insufficient_independent_repetitions"]
    )


@pytest.mark.parametrize("status", ["incomplete", "aborted", "duplicate"])
def test_ineligible_runs_cannot_satisfy_generation_repetitions(status):
    b, c = experiment()
    if status == "duplicate":
        b[2] = copy.deepcopy(b[1])
    else:
        b[2]["status"] = status
        if status == "aborted":
            b[2]["cases"][0]["incidents"] = [
                {"type": "cross_tenant", "evidence": "DO-NOT-EXPORT"}
            ]
    a = cm.compare_runs(b, c, change_type="generation")["analysis"]
    assert a["repetitions"]["baseline"] == 2
    assert a["repetitions"]["candidate"] == 3
    assert_generation_suppressed(a, "insufficient_independent_repetitions")
    assert a["runs"]["baseline"]["excluded"]
    if status == "aborted":
        assert a["isolation_incidents"]
        assert not a["isolation_incidents"][0]["in_selected_population"]


def test_retries_are_costs_not_generation_repetitions():
    b, c = experiment(counts=(1, 1))
    b[0]["cases"][0]["attempts"] = [
        {"number": i, "outcome": "evaluated"} for i in range(1, 4)
    ]
    a = cm.compare_runs(b, c, change_type="generation")["analysis"]
    assert a["repetitions"]["baseline"] == 1
    assert_generation_suppressed(a, "insufficient_independent_repetitions")


def test_valid_context_is_not_blocked_by_generation_repetition_guard():
    b, c = experiment(counts=(1, 1))
    a = cm.compare_runs(b, c, change_type="generation")["analysis"]
    assert selected_metric(a)["direction"] == "unfavorable"
    assert selected_metric(a)["interpretation_eligibility"]["allowed"]
    assert any(r["dimension"] == "retrieval" for r in a["regression_candidates"])
    assert_generation_suppressed(a, "insufficient_independent_repetitions")


@pytest.mark.parametrize(
    "condition", ["dirty", "population", "dataset", "missing_source"]
)
def test_other_approved_evidence_limits_suppress_generation(condition):
    b, c = experiment()
    if condition == "dirty":
        c[0]["code"]["dirty"] = True
    elif condition == "dataset":
        for r in c:
            r["dataset"]["dataset_digest"] = "f" * 64
    elif condition == "missing_source":
        for r in c:
            del r["corpus"]["documents"][0]["sha256"]
    else:
        for r in c:
            row = copy.deepcopy(r["cases"][0])
            row["case_id"] = "RAG-0002"
            r["cases"].append(row)
            r["selection"].update(
                selected=2, selected_case_ids=["RAG-0001", "RAG-0002"]
            )
    a = cm.compare_runs(b, c, change_type="generation")["analysis"]
    reason = {
        "dirty": "dirty_or_unverified_code",
        "dataset": "dataset_identity_not_equivalent",
        "population": "divergent_case_populations",
        "missing_source": "source_document_hashes_missing",
    }[condition]
    assert_generation_suppressed(a, reason)


def mutant_module(mutation):
    import ast
    import inspect
    from types import SimpleNamespace

    tree = ast.parse(inspect.getsource(cm))
    source = ast.unparse(tree)
    replacements = {
        "M-D2-01": (
            "if baseline_runs < minimum or candidate_runs < minimum:",
            "if False:",
        ),
        "M-D2-02": ("if technical['contradictions']:", "if False:"),
        "M-D2-04": (
            "if run['status'] != 'complete':",
            "if run['status'] not in {'complete', 'incomplete'}:",
        ),
        "M-D2-05": ("reason = 'duplicate_run_id'", "reason = None"),
        "M-D2-07": (
            "if interpretable and direct == 'unfavorable':",
            "if delta and delta * (preferred or 0) < 0:",
        ),
    }
    if mutation in replacements:
        old, new = replacements[mutation]
        assert old in source
        tree = ast.parse(source.replace(old, new, 1))
    elif mutation == "M-D2-03":
        targets = [
            n
            for f in tree.body
            if isinstance(f, ast.FunctionDef) and f.name == "comparability"
            for n in ast.walk(f)
            if isinstance(n, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == "clean" for t in n.targets)
        ]
        assert len(targets) == 1
        targets[0].value = ast.parse("bool(runs)", mode="eval").body
    elif mutation == "M-D2-06":
        targets = [
            value
            for node in ast.walk(tree)
            if isinstance(node, ast.Dict)
            for key, value in zip(node.keys, node.values)
            if isinstance(key, ast.Constant)
            and key.value == "direction"
            and isinstance(value, ast.Call)
            and isinstance(value.func, ast.Name)
            and value.func.id == "direction"
        ]
        assert len(targets) == 1
        targets[0].args[1] = ast.Name(id="preferred", ctx=ast.Load())
    else:
        raise AssertionError("unknown mutation")
    namespace = dict(cm.__dict__)
    exec(
        compile(ast.fix_missing_locations(tree), "<isolated-D2-mutant>", "exec"),
        namespace,
    )
    return SimpleNamespace(**namespace)


def dirty_guard_invariant(module):
    b, c = experiment()
    clean = module.compare_runs(b, c, change_type="generation")["analysis"]
    assert clean["comparability"]["status"] == "VALID_CONTROLLED"
    assert clean["conclusion"]["blocking_conditions"] == []
    c[0]["code"]["dirty"] = True
    dirty = module.compare_runs(b, c, change_type="generation")["analysis"]
    # This assertion fails even though the separate received-dirty blocker still
    # makes the global conclusion inconclusive. It targets comparability itself.
    assert (
        dirty["comparability"]["evaluator_compatibility"]["status"] == "unverified"
    ), "comparability dirty guard removed"
    assert dirty["comparability"]["status"] == "UNVERIFIED"
    assert dirty["conclusion"]["status"] == "inconclusive"


MUTATION_CASES = [
    ("M-D2-01", kind, counts) for kind, counts, contrad in PROBES if not contrad
] + [
    (f"M-D2-{n:02d}", "generation", (3, 3) if n in {2, 3, 4, 5} else (1, 1))
    for n in range(2, 8)
]


@pytest.mark.parametrize("mutation,kind,counts", MUTATION_CASES)
def test_D2_mutations_detect_specific_bypass(mutation, kind, counts):
    def invariant(module):
        if mutation == "M-D2-03":
            dirty_guard_invariant(module)
            return
        b, c = experiment(kind, counts, contradiction=mutation == "M-D2-02")
        if mutation == "M-D2-04":
            b[2]["status"] = "incomplete"
        if mutation == "M-D2-05":
            b[2] = copy.deepcopy(b[1])
        a = module.compare_runs(b, c, change_type=kind)["analysis"]
        if mutation == "M-D2-06":
            assert generation_metrics(a)
            assert all(
                m["cases"][0]["direction"] == "observed_change"
                for m in generation_metrics(a)
            )
            assert all(
                m["direction"] == "observed_change" for m in generation_metrics(a)
            ), "aggregate eligibility bypass"
        else:
            assert not any(
                r["dimension"] in GENERATION_DIMENSIONS
                for r in a["regression_candidates"]
            ), "generation T10 eligibility bypass"
        if mutation in {"M-D2-04", "M-D2-05"}:
            assert a["repetitions"]["baseline"] == 2

    invariant(cm)
    with pytest.raises(AssertionError):
        invariant(mutant_module(mutation))
    invariant(cm)


@pytest.mark.parametrize(
    "path",
    [
        "case",
        "aggregate",
        "candidate",
        "improvement",
        "observed",
        "eligibility",
        "legacy",
    ],
)
def test_serialization_refuses_interpretation_that_contradicts_policy(path):
    from apps.documents.evaluation.comparison import ComparisonError

    b, c = experiment(counts=(1, 1))
    report = envelope(cm.compare_runs(b, c, change_type="generation"))
    m = generation_metrics(report["analysis"])[0]
    if path == "eligibility":
        m["interpretation_eligibility"].update(allowed=True, reasons=[])
    elif path == "legacy":
        for metric in report["analysis"]["metrics"]:
            metric.pop("interpretation_eligibility", None)
            for case in metric["cases"]:
                case.pop("interpretation_eligibility", None)
        m["direction"] = "unfavorable"
    elif path == "case":
        m["cases"][0]["direction"] = "unfavorable"
    elif path == "aggregate":
        m["direction"] = "unfavorable"
    elif path == "observed":
        next(
            r
            for r in report["analysis"]["observed_changes"]
            if r["metric"] == m["metric"]
        )["direction"] = "unfavorable"
    elif path == "candidate":
        report["analysis"]["regression_candidates"].append(
            cm.candidate_record(
                "RAG-0001",
                m["dimension"],
                m["metric"],
                m["baseline"],
                m["candidate"],
                m["delta"],
                ["b-0", "c-0"],
                "VALID_CONTROLLED",
                "synthetic_bypass",
            )
        )
    else:
        report["analysis"]["improvements"].append(
            {
                "case_id": "RAG-0001",
                "dimension": m["dimension"],
                "metric": m["metric"],
                "delta": m["delta"],
                "confirmed": False,
            }
        )
    report["analysis_digest"] = report["comparison_id"] = cm.digest(report["analysis"])
    with pytest.raises(ComparisonError, match="Ineligible"):
        validate_comparison(report)


def test_previous_comparison_1_without_eligibility_metadata_is_still_readable():
    b, c = experiment()
    result = cm.compare_runs(b, c, change_type="generation")
    for m in result["analysis"]["metrics"]:
        m.pop("interpretation_eligibility")
        for case in m["cases"]:
            case.pop("interpretation_eligibility")
    result["analysis_digest"] = cm.digest(result["analysis"])
    validate_comparison(envelope(result))


def cli_report(b, c, kind, tmp_path, settings):
    settings.MEDIA_ROOT = tmp_path / "media"
    args = ["compare", "--change-type", kind]
    for flag, side in (("--baseline", b), ("--candidate", c)):
        for index, r in enumerate(side):
            path = tmp_path / (flag[2:] + str(index) + ".json")
            path.write_text(json.dumps(r))
            args.extend([flag, str(path)])
    output = tmp_path / "comparison.json"
    call_command("evaluate_rag", *args, "--output", str(output), stdout=io.StringIO())
    result = json.loads(output.read_text())
    validate_comparison(result)
    return result["analysis"]


@pytest.mark.parametrize("kind", GENERATION_TYPES)
@pytest.mark.parametrize("polarity", ["worse", "better", "unchanged"])
def test_positive_controls_real_cli(tmp_path, settings, kind, polarity):
    b, c = experiment(kind, polarity=polarity)
    a = cli_report(b, c, kind, tmp_path, settings)
    assert a["conclusion"]["blocking_conditions"] == []
    assert bool(
        [
            r
            for r in a["regression_candidates"]
            if r["dimension"] in GENERATION_DIMENSIONS
        ]
    ) == (polarity == "worse")
    assert bool(
        [r for r in a["improvements"] if r["dimension"] in GENERATION_DIMENSIONS]
    ) == (polarity == "better")


@pytest.mark.parametrize("status", ["incomplete", "aborted", "duplicate"])
def test_excluded_run_repetition_counts_real_cli(tmp_path, settings, status):
    b, c = experiment()
    if status == "duplicate":
        b[2] = copy.deepcopy(b[1])
    else:
        b[2]["status"] = status
    a = cli_report(b, c, "generation", tmp_path, settings)
    assert a["repetitions"]["baseline"] == 2
    assert_generation_suppressed(a, "insufficient_independent_repetitions")


def matrix_result(kind, contradiction, counts, provenance, polarity):
    b, c = experiment(
        kind,
        counts,
        contradiction=contradiction,
        provenance=provenance,
        polarity=polarity,
    )
    for side, is_candidate in ((b, False), (c, True)):
        for r in side:
            bad = (polarity == "worse" and is_candidate) or (
                polarity == "better" and not is_candidate
            )
            r["cases"][0]["latency_seconds"] = 2 if bad else 1
            r["cases"][0]["evaluation"]["sources"]["doc_precision"] = metric(
                0 if bad else 1, numerator=0 if bad else 1, denominator=1
            )
    result = cm.compare_runs(b, c, change_type=kind)
    return result
