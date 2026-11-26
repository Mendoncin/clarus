"""E-F05 pure evidence controls: each guard has otherwise valid evidence."""

import ast
import copy
from dataclasses import replace
from pathlib import Path

import pytest
from apps.documents.evaluation import uniformity as u

TOKEN = "a" * 64
FINGERPRINT = "f" * 64
LITERAL = "b" * 64
COMMIT = "ff07f4b270c0254d44f657cd40268d360167ebd8"


def evidence(count=2):
    reports, bindings = [], []
    for i in range(count):
        digest = f"{i + 1:064x}"
        run_id = f"00000000-0000-4000-8000-{i + 1:012d}"
        selected = (("C1", "c" * 64), ("C2", "d" * 64))
        role, index = (
            ("baseline", i) if i < count // 2 else ("candidate", i - count // 2)
        )
        bindings.append(
            u.SourceBinding(
                role,
                index,
                TOKEN,
                123,
                original_sha256=digest,
                delivered_sha256=digest,
                run_id=run_id,
                returned_sha256=digest,
                returned_run_id=run_id,
                selected=selected,
                commit=COMMIT,
                source_status="complete",
                source_completeness="complete",
                invoked=True,
                source_unchanged=True,
                snapshot_unchanged=True,
            )
        )
        reports.append(
            {
                "report_schema": "clarus.internal.offline-reevaluation/1",
                "operation_status": "completed",
                "source": {
                    "run_id": run_id,
                    "sha256": digest,
                    "schema": "clarus.ai-evaluation.run/1",
                    "commit": COMMIT,
                    "dirty": False,
                    "producer_variant": "phase-c-hardened",
                    "status": "complete",
                    "completeness": "complete",
                },
                "states": {
                    "scoring_validity": "complete",
                    "artifact_integrity": "verified",
                    "methodological_comparability": "not_assessed",
                },
                "artifacts": {"status": "verified"},
                "literal": {
                    "status": "verified_git_source",
                    "commit": COMMIT,
                    "value_sha256": LITERAL,
                },
                "population": {
                    "split": "dev",
                    "selected_case_ids": ["C1", "C2"],
                    "selected": 2,
                    "originally_evaluated": 2,
                    "originally_not_evaluated": 0,
                    "reevaluated": 2,
                    "not_reevaluated": 0,
                },
                "equivalence": "equal",
                "cases": [
                    {
                        "case_id": cid,
                        "case_digest": cd,
                        "position": n,
                        "original_outcome": "evaluated",
                        "status": "reevaluated",
                        "equivalence": "equal",
                        "evaluation_sha256": "e" * 64,
                        "historical_evaluation_sha256": "e" * 64,
                        "identity_status": "VERIFIED",
                        "identity": {
                            "fingerprint": FINGERPRINT,
                            "evidence_digest": "1" * 64,
                            "contract": "clarus.ai-evaluation.scorer-identity/1",
                            "manifest": {
                                "local_components": [{"path": "test-only"}],
                                "external_dependencies": [{"name": "test-only"}],
                                "environment": {"python": "test-only"},
                                "configuration": {"literal": "test-only"},
                            },
                            "provenance": {
                                "commit": COMMIT,
                                "location": "6" * 64,
                                "components": [{"path": "test-only"}],
                            },
                            "runtime_inventory": [{"name": "test-only"}],
                            "integrity": {"status": "VERIFIED", "issues": []},
                        },
                    }
                    for n, (cid, cd) in enumerate(selected)
                ],
            }
        )
    operation = u.OperationEvidence(
        TOKEN, 123, count // 2, count - count // 2, True, (COMMIT,)
    )
    return reports[: count // 2], reports[count // 2 :], bindings, operation


def assess(module=u, data=None):
    baseline, candidate, bindings, operation = data or evidence()
    return module.assess_uniformity(baseline, candidate, bindings, operation=operation)


def refused(result, code, status="not_established"):
    assert result["status"] == status, f"expected {status}: {code}"
    assert code in result["reasons"], f"missing reason: {code}"
    assert result["methodological_comparability"] == "not_assessed", (
        "comparability promoted"
    )
    assert set(result) == {
        "status",
        "methodological_comparability",
        "reasons",
        "scorer_fingerprint",
        "literal_value_sha256",
        "sources",
    }


@pytest.mark.parametrize("count", [2, 4, 6])
def test_P1_P3_pure_positive(count):
    data = evidence(count)
    before = copy.deepcopy(data)
    result = assess(data=data)
    assert result["status"] == "uniform_reproduction_established"
    assert result["methodological_comparability"] == "not_assessed"
    assert result["scorer_fingerprint"] == FINGERPRINT
    assert data == before and assess(data=data) == result


# Every mutation starts from evidence that independently passes the positive.
CASES = [
    ("divergent", "cases.1.equivalence", "divergent", "equivalence_divergent"),
    ("not_reevaluated", "cases.1.status", "not_reevaluated", "case_not_reevaluated"),
    ("incomplete", "operation_status", "aborted", "operation_incomplete"),
    (
        "unverified",
        "cases.1.identity.integrity.status",
        "UNVERIFIED",
        "identity_unverified",
    ),
    (
        "unverified_label",
        "cases.1.identity_status",
        "UNVERIFIED",
        "identity_unverified",
    ),
    ("fingerprint", "cases.1.identity.fingerprint", "2" * 64, "fingerprint_mismatch"),
    ("empty_fingerprint", "cases.1.identity.fingerprint", "", "identity_missing"),
    ("identity_missing", "cases.1.identity", None, "identity_missing"),
    ("identity_partial", "cases.1.identity.manifest", {}, "identity_missing"),
    (
        "issues",
        "cases.1.identity.integrity.issues",
        ["code_dirty"],
        "identity_unverified",
    ),
    ("literal", "literal.value_sha256", "3" * 64, "literal_mismatch"),
    ("literal_missing", "literal.value_sha256", None, "literal_missing"),
    ("literal_invalid", "literal.value_sha256", "bad", "literal_missing"),
    ("unknown_commit", "source.commit", "4" * 40, "eligibility_evidence_invalid"),
    ("dirty", "source.dirty", True, "eligibility_evidence_invalid"),
    ("holdout", "population.split", "holdout", "population_invalid"),
    ("artifacts", "artifacts.status", "invalid", "eligibility_evidence_invalid"),
    ("denominator", "population.selected", 1, "population_invalid"),
    ("count_bool", "population.selected", True, "population_invalid"),
    ("missing_population", "population", None, "population_invalid"),
    ("missing_cases", "cases", [], "population_invalid"),
    ("scorer_absent", "cases.1.evaluation_sha256", None, "evaluation_evidence_invalid"),
    ("sha_other", "source.sha256", "8" * 64, "source_sha256_mismatch"),
    (
        "id_other",
        "source.run_id",
        "00000000-0000-4000-8000-000000000099",
        "run_id_mismatch",
    ),
    ("missing_report_source", "source", None, "evidence_missing"),
    ("aggregate_divergent", "equivalence", "divergent", "equivalence_divergent"),
    ("not_checked", "cases.1.equivalence", "not_checked", "equivalence_divergent"),
    (
        "historical_incomplete",
        "source.status",
        "incomplete",
        "historical_run_incomplete",
    ),
    (
        "metrics_different",
        "cases.1.evaluation_sha256",
        "7" * 64,
        "evaluation_evidence_invalid",
    ),
    ("duplicate_case", "cases.1.case_id", "C1", "population_invalid"),
    ("missing_case_digest", "cases.1.case_digest", None, "population_invalid"),
]


def tamper(data, dotted, value):
    target = data[1][-1]
    parts = dotted.split(".")
    for part in parts[:-1]:
        target = target[int(part)] if isinstance(target, list) else target[part]
    target[int(parts[-1]) if isinstance(target, list) else parts[-1]] = value


@pytest.mark.parametrize("name,dotted,value,code", CASES, ids=[row[0] for row in CASES])
def test_N_A_guard(name, dotted, value, code):
    data = evidence(6)
    assert assess(data=data)["status"] == "uniform_reproduction_established"
    tamper(data, dotted, value)
    refused(assess(data=data), code)


@pytest.mark.parametrize(
    "field,value,code",
    [
        ("invoked", False, "reevaluation_missing"),
        ("source_unchanged", False, "source_run_changed"),
        ("snapshot_unchanged", False, "source_run_changed"),
        ("original_sha256", "9" * 64, "source_sha256_mismatch"),
        ("returned_sha256", "9" * 64, "source_sha256_mismatch"),
        ("returned_run_id", "wrong", "run_id_mismatch"),
        ("operation_token", "9" * 64, "operation_context_mismatch"),
        ("controller_pid", 999, "operation_context_mismatch"),
        ("error", "scorer_failed", "scorer_failed"),
        ("error", "isolation_failed", "isolation_failed"),
        ("error", "identity_failed", "identity_failed"),
    ],
)
def test_binding_failures(field, value, code):
    data = evidence()
    data[2][-1] = replace(data[2][-1], **{field: value})
    refused(assess(data=data), code)


def test_missing_evidence_and_operation():
    a, b, bindings, operation = evidence()
    for missing in ([], bindings[:1], [None]):
        refused(
            u.assess_uniformity(a, b, missing, operation=operation), "evidence_missing"
        )
    refused(u.assess_uniformity(a, b, bindings, operation=None), "evidence_missing")
    refused(
        u.assess_uniformity(a, b, bindings, operation=replace(operation, closed=False)),
        "operation_incomplete",
    )
    refused(
        u.assess_uniformity(
            a, b, bindings, operation=replace(operation, candidate_count=9)
        ),
        "operation_incomplete",
    )
    b[0] = None
    refused(
        u.assess_uniformity(a, b, bindings, operation=operation), "evidence_missing"
    )


@pytest.mark.parametrize("a,b", [([], []), ([], [{}]), ([{}], [])])
def test_N14_empty(a, b):
    refused(
        u.assess_uniformity(a, b, (), operation=None), "empty_sets", "not_applicable"
    )


def test_duplicate_id_different_bytes():
    a, b, bindings, op = evidence()
    bindings[-1] = replace(
        bindings[-1], run_id=bindings[0].run_id, returned_run_id=bindings[0].run_id
    )
    b[0]["source"]["run_id"] = bindings[0].run_id
    refused(u.assess_uniformity(a, b, bindings, operation=op), "duplicate_run_id")


def test_N8_self_consistent_unknown_producer():
    a, b, bindings, op = evidence()
    unknown = "9" * 40
    bindings[-1] = replace(bindings[-1], commit=unknown)
    b[0]["source"]["commit"] = b[0]["literal"]["commit"] = unknown
    refused(
        u.assess_uniformity(a, b, bindings, operation=op),
        "eligibility_evidence_invalid",
    )


def test_ineligible_and_operational_precedence():
    a, b, bindings, op = evidence()
    b[0] = None
    bindings[-1] = replace(
        bindings[-1], ineligible=True, error="unknown_producer", invoked=False
    )
    refused(
        u.assess_uniformity(a, b, bindings, operation=op),
        "unknown_producer",
        "not_applicable",
    )
    a[0] = None
    bindings[0] = replace(bindings[0], error="scorer_failed")
    result = u.assess_uniformity(a, b, bindings, operation=op)
    refused(result, "scorer_failed")
    assert "unknown_producer" in result["reasons"]


def test_pure_module_has_only_stdlib_imports_and_no_io():
    tree = ast.parse(Path(u.__file__).read_text())
    assert {
        node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)
    } == {"dataclasses", "uuid"}
    assert {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    } == {"re"}
    assert not {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)} & {
        "open",
        "print",
        "exec",
        "eval",
        "__import__",
    }


@pytest.mark.parametrize("bad", [None, [], [None], [["C1"]]])
def test_malformed_binding_population_fails_closed(bad):
    a, b, bindings, op = evidence()
    bindings[-1] = replace(bindings[-1], selected=bad)
    result = u.assess_uniformity(a, b, bindings, operation=op)
    assert result["status"] == "not_established"
    assert result["methodological_comparability"] == "not_assessed"


@pytest.mark.parametrize(
    "code", ["input_unavailable", "invalid_json", "snapshot_failed"]
)
def test_unexecuted_checks_do_not_claim_source_changed(code):
    a, b, bindings, op = evidence()
    b[0] = None
    bindings[-1] = replace(
        bindings[-1],
        error=code,
        invoked=False,
        source_unchanged=False,
        snapshot_unchanged=False,
    )
    result = u.assess_uniformity(a, b, bindings, operation=op)
    refused(result, code)
    assert "source_run_changed" not in result["reasons"]
