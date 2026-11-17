"""D.1: focused reproductions, adversarial invariants and isolated mutations."""

import ast
import copy
import inspect
import json

import pytest
from apps.documents.evaluation import comparison as cm
from apps.documents.evaluation.comparison_io import (
    envelope,
    load_run,
    validate_comparison,
)

from .test_evaluation_phase_d import metric, mutate_document, run, selected_metric


def valid_run(rid="baseline", **kwargs):
    result = run(rid, **kwargs)
    result["cases"][0]["evaluation"]["retrieval"]["metrics"] = {
        "hit_at_5": metric(True, numerator=3, denominator=3),
        "mrr_at_20": metric(1.0),
        "required_coverage_at_ctx": metric(1.0, numerator=3, denominator=3),
        "full_coverage_at_ctx": metric(True, numerator=3, denominator=3),
        "selection_loss": metric(0, numerator=0, denominator=3),
    }
    return result


def paired(change_type="retrieval"):
    b, c = valid_run(), valid_run("candidate")
    if change_type == "index":
        c["index"]["chunker_digest"] = "b" * 64
    elif change_type == "ingestion":
        mutate_document(c, "processed_text_sha256", "f" * 64)
    elif change_type in {"generation", "prompt", "end_to_end"}:
        c["pipeline"]["max_output_tokens"] = 2048
    else:
        c["pipeline"]["top_k"] = 6
    return b, c


def compare(b, c, change_type="retrieval", module=cm):
    return module.compare_runs([b], [c], change_type=change_type)["analysis"]


def generation_signals(r, value):
    evaluation = r["cases"][0]["evaluation"]
    evaluation["groundedness"]["canaries"] = [
        {
            "name": "synthetic-canary",
            "text": "DO-NOT-EXPORT",
            "literal_check": metric(value, matches=["DO-NOT-EXPORT"] if value else []),
        }
    ]
    evaluation["answerability"]["undue_refusal"] = metric(value)


def with_incident(r, code="cross_tenant"):
    incident = {"type": code, "reference": "DO-NOT-EXPORT", "evidence": "DO-NOT-EXPORT"}
    r["cases"][0]["incidents"] = [incident]
    # Duplicate top-level/attempt collection must not inflate the inventory.
    r["cases"][0]["attempts"] = [
        {"outcome": "isolation_violated", "incidents": [incident]}
    ]
    return r


def loss(r, value, *, status="computed"):
    r["cases"][0]["evaluation"]["retrieval"]["metrics"]["selection_loss"] = (
        metric(value, numerator=value, denominator=3)
        if status == "computed"
        else {"status": status, "value": None}
    )


@pytest.mark.parametrize(
    "kind", ["retrieval", "index", "ingestion"], ids=["D1-01", "D1-02-P6b", "D1-03"]
)
@pytest.mark.parametrize("baseline,candidate", [(False, True), (True, False)])
def test_P6b_focused_types_keep_generation_descriptive(kind, baseline, candidate):
    b, c = paired(kind)
    generation_signals(b, baseline)
    generation_signals(c, candidate)
    c["cases"][0]["evaluation"]["retrieval"]["metrics"]["hit_at_5"] = metric(
        False, numerator=0, denominator=3
    )
    a = compare(b, c, kind)
    assert a["repetitions"]["required_per_side"] == 1
    if kind == "index":
        assert a["comparability"]["status"] == "VALID_CONTROLLED"
    elif kind == "ingestion":
        assert (
            "anchor_revalidation_unverifiable_in_run_1"
            in a["conclusion"]["blocking_conditions"]
        )
    for m in a["metrics"]:
        if m["dimension"] in {"groundedness", "answerability"} and m["delta"]:
            assert m["interpretation"] == "noncausal_observation_only"
            assert m["direction"] == "observed_change"
            assert all(pair["direction"] == "observed_change" for pair in m["cases"])
    assert not any(
        r["dimension"] in {"groundedness", "answerability"}
        for r in a["regression_candidates"]
    )
    assert not any(
        r["dimension"] in {"groundedness", "answerability"} for r in a["improvements"]
    )
    assert selected_metric(a)["delta"] == -1
    if kind == "ingestion":
        # D.2 enforces the already-approved missing-anchor-evidence limitation
        # at interpretation time as well as on the overall conclusion.
        assert selected_metric(a)["direction"] == "observed_change"
        assert not any(r["metric"] == "hit_at_5" for r in a["regression_candidates"])
    else:
        assert selected_metric(a)["direction"] == "unfavorable"
        assert any(r["metric"] == "hit_at_5" for r in a["regression_candidates"])
    assert "DO-NOT-EXPORT" not in json.dumps(a)


@pytest.mark.parametrize("kind", ["generation", "prompt", "end_to_end"])
@pytest.mark.parametrize(
    "bn,cn", [(1, 1), (2, 3), (3, 3)], ids=["D1-04", "D1-05", "D1-06"]
)
def test_generation_repetition_policy_unchanged(kind, bn, cn):
    b, c = paired(kind)
    if kind == "prompt":
        c["pipeline"]["max_output_tokens"] = b["pipeline"]["max_output_tokens"]
        c["pipeline"]["grounding_reminder_digest"] = "f" * 64
    baseline, candidate = [], []
    for side, template, count in ((baseline, b, bn), (candidate, c, cn)):
        for i in range(count):
            r = copy.deepcopy(template)
            r["run_id"] += f"-{i}"
            side.append(r)
    a = cm.compare_runs(baseline, candidate, change_type=kind)["analysis"]
    assert a["repetitions"]["required_per_side"] == 3
    assert (
        "insufficient_independent_repetitions" in a["conclusion"]["blocking_conditions"]
    ) == (bn < 3 or cn < 3)
    assert a["conclusion"]["confirmed_regressions"] == []
    assert a["conclusion"]["quality_approval"] is None


def test_D1_07_contradiction_still_requires_3_plus_3():
    b, c = paired("index")
    c["pipeline"]["max_output_tokens"] = 2048
    a = compare(b, c, "index")
    assert a["comparability"]["contradictions"]
    assert a["repetitions"]["required_per_side"] == 3
    assert a["conclusion"]["status"] == "inconclusive"


@pytest.mark.parametrize(
    "candidate_hit", [False, True], ids=["D1-11-worse", "D1-12-better"]
)
def test_P1_invalid_has_only_descriptive_metrics(candidate_hit):
    b, c = paired()
    mutate_document(c, "sha256", "f" * 64)
    b["cases"][0]["evaluation"]["retrieval"]["metrics"]["hit_at_5"] = metric(
        not candidate_hit
    )
    c["cases"][0]["evaluation"]["retrieval"]["metrics"]["hit_at_5"] = metric(
        candidate_hit
    )
    loss(b, 1)
    loss(c, 3)
    a = compare(b, c)
    assert a["comparability"]["status"] == "INVALID"
    assert not a["regression_candidates"]
    assert not a["improvements"]
    assert selected_metric(a)["delta"] in {-1, 1}
    assert selected_metric(a, "selection_loss")["delta"] == 2
    for m in a["metrics"]:
        assert m["interpretation"] == "noncausal_observation_only"
        if m["delta"]:
            assert m["direction"] == "observed_change"
    assert a["observed_changes"]
    assert a["conclusion"]["status"] == "inconclusive"
    assert a["conclusion"]["confirmed_regressions"] == []


def test_D1_13_invalid_retains_isolation_and_operational_errors():
    b, c = paired()
    mutate_document(c, "sha256", "f" * 64)
    incident = with_incident(valid_run("excluded", status="aborted", split="all"))
    incident["operation_error"] = {"outcome": "infra_timeout"}
    incident["cases"][0]["outcome"] = "infra_timeout"
    a = cm.compare_runs([b], [c, incident], change_type="retrieval")["analysis"]
    assert a["comparability"]["status"] == "INVALID"
    assert a["isolation_incidents"]
    received = next(
        r for r in a["runs"]["candidate"]["received"] if r["run_id"] == "excluded"
    )
    assert received["not_evaluated"][0]["outcome"] == "infra_timeout"
    assert not any(r["dimension"] != "isolation" for r in a["regression_candidates"])
    assert all(r["severity"] is None for r in a["regression_candidates"])
    validate_comparison(
        envelope(cm.compare_runs([b], [c, incident], change_type="retrieval"))
    )


@pytest.mark.parametrize(
    "status,split,inside",
    [
        ("complete", "dev", True),
        ("complete", "holdout", False),
        ("complete", "all", False),
        ("incomplete", "dev", False),
        ("aborted", "dev", False),
        ("aborted", "all", False),
    ],
    ids=["D1-17", "D1-16", "all", "D1-15", "aborted", "D1-14-P13b"],
)
@pytest.mark.parametrize("side", ["baseline", "candidate"])
def test_P13b_inventory_is_independent_of_metric_eligibility(
    status, split, inside, side
):
    b, c = paired()
    extra = with_incident(valid_run("incident-run", status=status, split=split))
    extra["pipeline"]["top_k"] = (
        b["pipeline"]["top_k"] if side == "baseline" else c["pipeline"]["top_k"]
    )
    baseline = [b] + ([extra] if side == "baseline" else [])
    candidate = [c] + ([extra] if side == "candidate" else [])
    a = cm.compare_runs(baseline, candidate, change_type="retrieval")["analysis"]
    assert len(a["isolation_incidents"]) == 1
    i = a["isolation_incidents"][0]
    assert i["run_id"] == "incident-run" and i["side"] == side
    assert i["run_status"] == status and i["declared_split"] == split
    assert i["in_selected_population"] is inside
    assert bool(i["exclusion_reasons"]) is not inside
    if not inside:
        if status != "complete":
            assert "status_" + status in i["exclusion_reasons"]
        if split != "dev":
            assert (
                "split_membership_unverified" if split == "all" else "different_split"
            ) in i["exclusion_reasons"]
        assert not a["regression_candidates"]
        assert selected_metric(a)["case_count"] == 1
        assert a["repetitions"][side] == 1
    assert "DO-NOT-EXPORT" not in json.dumps(a)
    validate_comparison(
        envelope(cm.compare_runs(baseline, candidate, change_type="retrieval"))
    )


def test_D1_18_no_artificial_incidents_and_multiple_deduplicated_codes():
    b, c = paired()
    assert not compare(b, c)["isolation_incidents"]
    with_incident(c)
    c["cases"][0]["incidents"].append({"type": "cross_assistant_or_decoy"})
    assert len(compare(b, c)["isolation_incidents"]) == 2


@pytest.mark.parametrize(
    "name,value",
    [
        ("required_coverage_at_ctx", -0.1),
        ("required_coverage_at_ctx", 7.0),
        ("mrr_at_20", -0.1),
        ("mrr_at_20", 5.0),
        ("selection_loss", -3),
        ("selection_loss", 2.5),
        ("selection_loss", "3"),
        ("selection_loss", True),
        ("hit_at_5", "true"),
        ("hit_at_5", 1),
        ("full_coverage_at_ctx", 0),
        ("required_coverage_at_ctx", True),
        ("mrr_at_20", False),
        ("required_coverage_at_ctx", float("nan")),
        ("mrr_at_20", float("inf")),
        ("selection_loss", None),
    ],
)
def test_D1_19_to_25_invalid_metric_domains(name, value):
    r = valid_run()
    r["cases"][0]["evaluation"]["retrieval"]["metrics"][name] = metric(value)
    with pytest.raises(cm.ComparisonError):
        cm.validate_run(r)


@pytest.mark.parametrize(
    "name,values",
    [
        ("hit_at_5", [False, True]),
        ("full_coverage_at_ctx", [False, True]),
        ("required_coverage_at_ctx", [0, 1]),
        ("mrr_at_20", [0, 1]),
        ("selection_loss", [0, 3]),
    ],
)
def test_D1_23_valid_metric_boundaries(name, values):
    for value in values:
        r = valid_run()
        r["cases"][0]["evaluation"]["retrieval"]["metrics"][name] = metric(value)
        assert cm.validate_run(r) is r


@pytest.mark.parametrize("status", ["not_applicable", "inconclusive"])
def test_D1_24_states_without_fabricated_values(status):
    b, c = paired()
    loss(c, None, status=status)
    m = selected_metric(compare(b, c), "selection_loss")
    assert m["delta"] is None
    assert m["excluded_cases"][0]["reasons"][0]["reason"] == status


@pytest.mark.parametrize(
    "bv,cv,expected",
    [(1, 3, "unfavorable"), (3, 1, "favorable"), (2, 2, "unchanged")],
    ids=["D1-26", "D1-27", "D1-28"],
)
def test_selection_loss_direction(bv, cv, expected):
    b, c = paired()
    loss(b, bv)
    loss(c, cv)
    a = compare(b, c)
    assert a["comparability"]["status"] == "VALID_CONTROLLED"
    m = selected_metric(a, "selection_loss")
    assert m["delta"] == cv - bv
    assert m["direction"] == expected
    assert m["cases"][0]["direction"] == expected
    flagged = [r for r in a["regression_candidates"] if r["metric"] == "selection_loss"]
    assert bool(flagged) == (expected == "unfavorable")
    assert all(r["severity"] is None and not r["confirmed_regression"] for r in flagged)


@pytest.mark.parametrize("bv,cv,hb,hc", [(1, 3, False, True), (3, 1, True, False)])
def test_D1_30_no_compensation_for_selection_loss(bv, cv, hb, hc):
    b, c = paired()
    loss(b, bv)
    loss(c, cv)
    for r, value in ((b, hb), (c, hc)):
        r["cases"][0]["evaluation"]["retrieval"]["metrics"]["hit_at_5"] = metric(value)
    a = compare(b, c)
    assert (
        selected_metric(a)["direction"]
        != selected_metric(a, "selection_loss")["direction"]
    )
    assert a["regression_candidates"] and a["improvements"]
    assert a["conclusion"]["quality_approval"] is None


def test_D1_29_X3_direction_mutant_is_killed():
    namespace = dict(cm.__dict__)
    specs = dict(cm.METRICS)
    dimension, path, _ = specs["selection_loss"]
    specs["selection_loss"] = (dimension, path, 1)
    namespace["METRICS"] = specs
    # Isolated local-source execution rebinds functions to the mutated namespace.
    source = inspect.getsource(cm)
    exec(compile(source, "<D1-X3>", "exec"), namespace)
    namespace["METRICS"] = specs
    from types import SimpleNamespace

    mutant = SimpleNamespace(**namespace)
    b, c = paired()
    loss(b, 1)
    loss(c, 3)
    real = compare(b, c)
    changed = compare(b, c, module=mutant)
    assert (
        real["comparability"]["status"]
        == changed["comparability"]["status"]
        == "VALID_CONTROLLED"
    )
    assert selected_metric(real, "selection_loss")["direction"] == "unfavorable"
    with pytest.raises(AssertionError):
        assert selected_metric(changed, "selection_loss")["direction"] == "unfavorable"
    assert selected_metric(changed, "selection_loss")["direction"] == "favorable"
    assert cm.METRICS["selection_loss"][2] == -1


@pytest.mark.parametrize(
    "name", ["doc_precision", "precision_on_judged_documents", "judgment_coverage"]
)
@pytest.mark.parametrize("value", [-0.1, 1.1, True])
def test_source_fraction_domains(name, value):
    r = valid_run()
    r["cases"][0]["evaluation"]["sources"][name] = metric(value)
    with pytest.raises(cm.ComparisonError, match="D-08 metric domain"):
        cm.validate_run(r)


@pytest.mark.parametrize("value", [0, 1])
def test_doc_precision_boundaries(value):
    r = valid_run()
    r["cases"][0]["evaluation"]["sources"]["doc_precision"] = metric(
        value, numerator=value, denominator=1
    )
    assert cm.validate_run(r) is r


@pytest.mark.parametrize(
    "name,value,counts",
    [
        ("required_coverage_at_ctx", 1.0, {"numerator": 2, "denominator": 1}),
        ("required_coverage_at_ctx", 0.0, {"numerator": 0, "denominator": 0}),
        ("doc_precision", 1.0, {"numerator": True, "denominator": 1}),
        ("doc_precision", 0.0, {"numerator": 0, "denominator": -1}),
        ("selection_loss", 1, {"numerator": 0, "denominator": 3}),
        ("selection_loss", 1, {"denominator": 0}),
        ("selection_loss", 0, {"numerator": 0.0, "denominator": 3}),
    ],
)
def test_metric_count_coherence(name, value, counts):
    r = valid_run()
    dimension = "sources" if name == "doc_precision" else "retrieval"
    destination = r["cases"][0]["evaluation"][dimension]
    if dimension == "retrieval":
        destination = destination["metrics"]
    destination[name] = metric(value, **counts)
    with pytest.raises(cm.ComparisonError, match="D-08 metric domain"):
        cm.validate_run(r)


def test_zero_selection_loss_with_zero_eligible_groups_is_a_valid_count():
    b, c = paired()
    for r in (b, c):
        r["cases"][0]["evaluation"]["retrieval"]["metrics"]["selection_loss"] = metric(
            0, numerator=0, denominator=0
        )
    m = selected_metric(compare(b, c), "selection_loss")
    assert m["case_count"] == 1 and m["delta"] == 0
    assert m["cases"][0]["observations"][0]["denominator"] == 0


def test_computed_without_value_and_diagnostic_at_reader_boundary(tmp_path):
    r = valid_run()
    r["cases"][0]["evaluation"]["retrieval"]["metrics"]["selection_loss"] = {
        "status": "computed"
    }
    with pytest.raises(cm.ComparisonError):
        cm.validate_run(r)
    r["cases"][0]["evaluation"]["retrieval"]["metrics"]["selection_loss"] = metric(-3)
    path = tmp_path / "synthetic-run.json"
    path.write_text(json.dumps(r))
    with pytest.raises(
        cm.ComparisonError,
        match="Invalid D-08 metric domain: retrieval.metrics.selection_loss",
    ):
        load_run(path)


def test_invalid_retains_in_population_isolation_without_metric_candidates():
    b, c = paired()
    mutate_document(c, "sha256", "f" * 64)
    with_incident(c)
    c["cases"][0]["latency_seconds"] = 9
    a = compare(b, c)
    assert a["comparability"]["status"] == "INVALID"
    assert selected_metric(a, "latency_seconds")["delta"] == 8
    assert a["isolation_incidents"][0]["in_selected_population"]
    assert a["regression_candidates"]
    assert all(
        r["dimension"] == "isolation" and r["severity"] is None
        for r in a["regression_candidates"]
    )


def test_excluded_case_digest_incident_is_outside_paired_population():
    b, c = paired()
    with_incident(c)
    c["cases"][0]["case_digest"] = "f" * 64
    a = compare(b, c)
    assert a["isolation_incidents"][0]["exclusion_reasons"] == [
        "case_not_in_paired_population"
    ]
    assert not a["isolation_incidents"][0]["in_selected_population"]
    assert not a["regression_candidates"]


def test_unknown_split_preflight_remains_visible():
    b, c = paired()
    partial = {
        "report_schema": cm.RUN_SCHEMA,
        "run_id": "preflight",
        "status": "aborted",
        "operation_error": {
            "outcome": "isolation_violated",
            "incident": {
                "type": "foreign_assistant_metadata",
                "reference": "DO-NOT-EXPORT",
            },
        },
    }
    a = cm.compare_runs([b], [c, partial], change_type="retrieval")["analysis"]
    i = a["isolation_incidents"][0]
    assert i["declared_split"] is None and i["case_id"] is None
    assert not i["in_selected_population"]
    assert "status_aborted" in i["exclusion_reasons"]
    assert "DO-NOT-EXPORT" not in json.dumps(a)


def test_existing_comparison_1_without_optional_incident_metadata_still_validates():
    b, c = paired()
    with_incident(c)
    comparison = cm.compare_runs([b], [c], change_type="retrieval")
    for incident in comparison["analysis"]["isolation_incidents"]:
        for key in ("declared_split", "in_selected_population", "exclusion_reasons"):
            incident.pop(key)
    for record in comparison["analysis"]["regression_candidates"]:
        if record["dimension"] == "isolation":
            for key in (
                "declared_split",
                "in_selected_population",
                "exclusion_reasons",
            ):
                record["candidate"].pop(key, None)
    for side in ("baseline", "candidate"):
        for received in comparison["analysis"]["runs"][side]["received"]:
            received.pop("operation_outcome", None)
    comparison["analysis_digest"] = cm.digest(comparison["analysis"])
    validate_comparison(envelope(comparison))


def mutant_module(mutation):
    from types import SimpleNamespace

    namespace = dict(cm.__dict__)
    source = ast.unparse(ast.parse(inspect.getsource(cm)))
    changes = {
        "M3": ("technical_status != 'INVALID'", "True"),
        "M4": (
            "isolation_incidents(baseline, candidate, split)",
            "isolation_incidents(b, c, split)",
        ),
        "M5": (
            "                validate_metric_domain(path, metric)",
            "                pass",
        ),
    }
    if mutation in changes:
        old, new = changes[mutation]
        # M4 replacement targets the call, not the function declaration.
        if mutation == "M4":
            old, new = "incidents = " + old, "incidents = " + new
        assert old in source
        source = source.replace(old, new, 1)
    exec(compile(source, "<isolated-D1-mutant>", "exec"), namespace)
    if mutation in {"M1", "M2"}:
        namespace["FOCUSED_CHANGE_TYPES"] = cm.FOCUSED_CHANGE_TYPES - {
            "index" if mutation == "M1" else "ingestion"
        }
    return SimpleNamespace(**namespace)


def mutation_invariant(module, mutation):
    if mutation in {"M1", "M2"}:
        kind = "index" if mutation == "M1" else "ingestion"
        b, c = paired(kind)
        generation_signals(b, False)
        generation_signals(c, True)
        a = compare(b, c, kind, module=module)
        assert not any(
            r["dimension"] in {"groundedness", "answerability"}
            for r in a["regression_candidates"]
        )
        if mutation == "M2":
            # Missing anchor proof now independently blocks ingestion. Check
            # the focused-scope reason itself so that guard is still exercised
            # without fabricating a LIMITED attestation or disabling evidence.
            assert (
                "noncausal_observation_only"
                in selected_metric(a, "undue_refusal")["interpretation_eligibility"][
                    "reasons"
                ]
            )
    elif mutation == "M3":
        b, c = paired()
        mutate_document(c, "sha256", "f" * 64)
        loss(b, 1)
        loss(c, 3)
        a = compare(b, c, module=module)
        assert a["comparability"]["status"] == "INVALID"
        assert not a["regression_candidates"]
    elif mutation == "M4":
        b, c = paired()
        extra = with_incident(valid_run("excluded", status="aborted", split="all"))
        a = module.compare_runs([b], [c, extra], change_type="retrieval")["analysis"]
        assert a["repetitions"]["candidate"] == 1
        assert len(a["isolation_incidents"]) == 1
    else:
        r = valid_run()
        r["cases"][0]["evaluation"]["retrieval"]["metrics"][
            "required_coverage_at_ctx"
        ] = metric(7.0)
        rejected = False
        try:
            module.validate_run(r)
        except module.ComparisonError:
            rejected = True
        assert rejected, "impossible coverage was accepted"


@pytest.mark.parametrize("mutation", ["M1", "M2", "M3", "M4", "M5"])
def test_D1_focused_mutations_killed(mutation):
    mutation_invariant(cm, mutation)
    mutant = mutant_module(mutation)
    with pytest.raises(AssertionError):
        mutation_invariant(mutant, mutation)
    mutation_invariant(cm, mutation)  # Legitimate code still enforces the property.


def test_cli_rejects_impossible_metric_before_output(tmp_path, settings):
    from django.core.management import call_command
    from django.core.management.base import CommandError

    settings.MEDIA_ROOT = tmp_path / "media"
    b, c = paired()
    c["cases"][0]["evaluation"]["retrieval"]["metrics"]["mrr_at_20"] = metric(5.0)
    bp, cp, output = (
        tmp_path / name for name in ("b.json", "c.json", "comparison.json")
    )
    bp.write_text(json.dumps(b))
    cp.write_text(json.dumps(c))
    before = cp.read_bytes()
    with pytest.raises(CommandError, match="Invalid D-08 metric domain"):
        call_command(
            "evaluate_rag",
            "compare",
            "--baseline",
            str(bp),
            "--candidate",
            str(cp),
            "--change-type",
            "retrieval",
            "--output",
            str(output),
        )
    assert not output.exists()
    assert cp.read_bytes() == before
