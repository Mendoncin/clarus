"""Pure E-F05 A1 evidence predicate. Consistency is not origin authentication.

Only the local controller can establish the external events represented here.
This module has no I/O, scorer, comparator, metric or mutable global state.
"""

import re
from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True)
class OperationEvidence:
    token: str
    controller_pid: int
    baseline_count: int
    candidate_count: int
    closed: bool
    producers: tuple


@dataclass(frozen=True)
class SourceBinding:
    role: str
    index: int
    operation_token: str
    controller_pid: int
    original_sha256: str = ""
    delivered_sha256: str = ""
    run_id: str = ""
    returned_sha256: str = ""
    returned_run_id: str = ""
    selected: tuple = ()  # (case_id, case_digest), from the strict snapshot reader
    commit: str = ""
    source_status: str = ""
    source_completeness: str = ""
    invoked: bool = False
    source_unchanged: bool = False
    snapshot_unchanged: bool = False
    error: str = ""
    ineligible: bool = False


def _digest(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _run_id(value):
    try:
        return isinstance(value, str) and str(UUID(value)) == value
    except (ValueError, TypeError, AttributeError):
        return False


def _identity_shape(identity):
    """Structural defense only; E-F04/E-F03 validate and corroborate the reply.

    Never recompute the fingerprint or replace the scorer's identity decision.
    """
    if (
        set(identity)
        != {
            "contract",
            "manifest",
            "runtime_inventory",
            "provenance",
            "integrity",
            "fingerprint",
            "evidence_digest",
        }
        or identity.get("contract") != "clarus.ai-evaluation.scorer-identity/1"
    ):
        return False
    manifest, provenance = identity.get("manifest"), identity.get("provenance")
    if not isinstance(manifest, dict) or set(manifest) != {
        "local_components",
        "external_dependencies",
        "environment",
        "configuration",
    }:
        return False
    if not all(
        isinstance(manifest[k], list) and manifest[k]
        for k in ("local_components", "external_dependencies")
    ):
        return False
    if not all(
        isinstance(manifest[k], dict) and manifest[k]
        for k in ("environment", "configuration")
    ):
        return False
    return (
        isinstance(provenance, dict)
        and set(provenance) == {"commit", "location", "components"}
        and isinstance(provenance["commit"], str)
        and _digest(provenance["location"])
        and isinstance(provenance["components"], list)
        and bool(provenance["components"])
        and isinstance(identity.get("runtime_inventory"), list)
        and bool(identity["runtime_inventory"])
        and all(isinstance(row, dict) for row in identity["runtime_inventory"])
    )


def _result(status, reasons, bindings=(), fingerprint=None, literal=None):
    # Explicit projection: never forward reports, exceptions, paths or payloads.
    return {
        "status": status,
        "methodological_comparability": "not_assessed",
        "reasons": sorted(set(reasons)),
        "scorer_fingerprint": fingerprint,
        "literal_value_sha256": literal,
        "sources": [
            {
                "role": b.role,
                "index": b.index,
                "run_id": b.run_id if _run_id(b.run_id) else "",
                "original_sha256": b.original_sha256,
                "delivered_sha256": b.delivered_sha256,
                "returned_sha256": b.returned_sha256
                if _digest(b.returned_sha256)
                else "",
                "returned_run_id": b.returned_run_id
                if _run_id(b.returned_run_id)
                else "",
                "verification": "failed" if reasons else "verified",
            }
            for b in bindings
        ],
    }


def assess_uniformity(
    results_baseline, results_candidate, source_bindings, *, operation
):
    """Fail closed on malformed structured evidence; never perform I/O."""
    try:
        return _assess_uniformity(
            results_baseline, results_candidate, source_bindings, operation=operation
        )
    except (
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
        RecursionError,
    ):
        return _result("not_established", ["evidence_invalid"])


def _assess_uniformity(
    results_baseline, results_candidate, source_bindings, *, operation
):
    """Check R1–R7 over current-operation evidence, without authenticating it.

    Inputs are lists/tuples of E-F04 in-memory dictionaries (or None on failure),
    immutable SourceBindings and a closed OperationEvidence. No persisted report
    is an accepted input to the controller. Synthetic evidence is useful solely
    for tests of this predicate, not an independent proof of operational events.
    """
    if not all(
        isinstance(v, (list, tuple)) for v in (results_baseline, results_candidate)
    ):
        return _result("not_applicable", ["invalid_sets"])
    if not results_baseline or not results_candidate:
        return _result("not_applicable", ["empty_sets"])
    if not isinstance(operation, OperationEvidence) or not isinstance(
        source_bindings, (list, tuple)
    ):
        return _result("not_established", ["evidence_missing"])
    if not all(isinstance(b, SourceBinding) for b in source_bindings):
        return _result("not_established", ["evidence_missing"])
    bindings = tuple(source_bindings)
    reports = [
        *(("baseline", i, r) for i, r in enumerate(results_baseline)),
        *(("candidate", i, r) for i, r in enumerate(results_candidate)),
    ]
    expected = [(role, i) for role, i, _ in reports]
    if [(b.role, b.index) for b in bindings] != expected:
        return _result("not_established", ["evidence_missing"], bindings)
    reasons = set()
    ineligible = False
    domain_reasons = set()
    if (
        operation.closed is not True
        or not _digest(operation.token)
        or type(operation.controller_pid) is not int
        or operation.controller_pid <= 0
        or type(operation.baseline_count) is not int
        or type(operation.candidate_count) is not int
        or operation.baseline_count != len(results_baseline)
        or operation.candidate_count != len(results_candidate)
    ):
        reasons.add("operation_incomplete")
    fingerprints, literals, ids = set(), set(), set()
    for b, (_, _, report) in zip(bindings, reports, strict=True):
        if (
            b.operation_token != operation.token
            or b.controller_pid != operation.controller_pid
        ):
            reasons.add("operation_context_mismatch")
        if b.error:
            # Error codes are whitelisted by the controller; never echo arbitrary text.
            if b.ineligible:
                ineligible = True
                domain_reasons.add(
                    b.error if b.error in DOMAIN_ERRORS else "run_ineligible"
                )
            else:
                reasons.add(
                    b.error if b.error in OPERATION_ERRORS else "reevaluation_failed"
                )
        if b.ineligible:
            ineligible = True
            continue
        if b.error and report is None:
            # A recorded failure already blocks the whole operation. Checks
            # that never ran are not evidence that a source actually changed.
            continue
        if b.invoked is not True:
            reasons.add("reevaluation_missing")
        if b.source_unchanged is not True or b.snapshot_unchanged is not True:
            reasons.add("source_run_changed")
        if not _digest(b.original_sha256) or b.original_sha256 != b.delivered_sha256:
            reasons.add("source_sha256_mismatch")
        if not isinstance(report, dict):
            reasons.add("evidence_missing")
            continue
        if report.get("report_schema") != "clarus.internal.offline-reevaluation/1":
            reasons.add("evidence_invalid")
        if report.get("operation_status") != "completed":
            reasons.add("operation_incomplete")
        source = report.get("source")
        if not isinstance(source, dict):
            reasons.add("evidence_missing")
            continue
        if (
            source.get("sha256") != b.delivered_sha256
            or b.returned_sha256 != b.delivered_sha256
        ):
            reasons.add("source_sha256_mismatch")
        if (
            not _run_id(b.run_id)
            or source.get("run_id") != b.run_id
            or b.returned_run_id != b.run_id
        ):
            reasons.add("run_id_mismatch")
        if b.run_id in ids:
            reasons.add("duplicate_run_id")
        ids.add(b.run_id)
        if (
            source.get("schema") != "clarus.ai-evaluation.run/1"
            or source.get("dirty") is not False
            or source.get("commit") != b.commit
            or b.commit not in operation.producers
            or source.get("producer_variant") != "phase-c-hardened"
        ):
            reasons.add("eligibility_evidence_invalid")
        if (
            source.get("status") != b.source_status
            or source.get("completeness") != b.source_completeness
            or source.get("status") != "complete"
            or source.get("completeness") != "complete"
        ):
            reasons.add("historical_run_incomplete")
        states, artifacts = report.get("states"), report.get("artifacts")
        if (
            not isinstance(states, dict)
            or states.get("scoring_validity") != "complete"
            or states.get("artifact_integrity") != "verified"
            or states.get("methodological_comparability") != "not_assessed"
            or not isinstance(artifacts, dict)
            or artifacts.get("status") != "verified"
        ):
            reasons.add("eligibility_evidence_invalid")
        literal = report.get("literal")
        if (
            not isinstance(literal, dict)
            or literal.get("status") != "verified_git_source"
            or literal.get("commit") != b.commit
            or not _digest(literal.get("value_sha256"))
        ):
            reasons.add("literal_missing")
        else:
            literals.add(literal["value_sha256"])
        population, cases = report.get("population"), report.get("cases")
        if not isinstance(population, dict) or not isinstance(cases, list):
            reasons.add("population_invalid")
            continue
        selected = [pair[0] for pair in b.selected]
        n = len(selected)
        if (
            not n
            or len(set(selected)) != n
            or population.get("split") != "dev"
            or population.get("selected_case_ids") != selected
            or len(cases) != n
            or any(
                type(population.get(k)) is not int or population[k] != v
                for k, v in {
                    "selected": n,
                    "originally_evaluated": n,
                    "originally_not_evaluated": 0,
                    "reevaluated": n,
                    "not_reevaluated": 0,
                }.items()
            )
        ):
            reasons.add("population_invalid")
        if report.get("equivalence") != "equal":
            reasons.add("equivalence_divergent")
        for position, case in enumerate(cases):
            if not isinstance(case, dict):
                reasons.add("population_invalid")
                continue
            if (
                position >= n
                or (case.get("case_id"), case.get("case_digest"))
                != b.selected[position]
                or type(case.get("position")) is not int
                or case["position"] != position
            ):
                reasons.add("population_invalid")
            if (
                case.get("status") != "reevaluated"
                or case.get("original_outcome") != "evaluated"
            ):
                reasons.add("case_not_reevaluated")
            if case.get("equivalence") != "equal":
                reasons.add("equivalence_divergent")
            # These are E-F04 hashes of exact canonical bytes, not new scoring.
            if not _digest(case.get("evaluation_sha256")) or case[
                "evaluation_sha256"
            ] != case.get("historical_evaluation_sha256"):
                reasons.add("evaluation_evidence_invalid")
            identity = case.get("identity")
            if not isinstance(identity, dict):
                reasons.add("identity_missing")
                continue
            integrity = identity.get("integrity")
            if (
                case.get("identity_status") != "VERIFIED"
                or not isinstance(integrity, dict)
                or integrity.get("status") != "VERIFIED"
                or integrity.get("issues") != []
            ):
                reasons.add("identity_unverified")
            if (
                not _digest(identity.get("fingerprint"))
                or not _digest(identity.get("evidence_digest"))
                or not _identity_shape(identity)
            ):
                reasons.add("identity_missing")
            else:
                fingerprints.add(identity["fingerprint"])
    if len(fingerprints) > 1:
        reasons.add("fingerprint_mismatch")
    if not fingerprints and not ineligible:
        reasons.add("identity_missing")
    if len(literals) > 1:
        reasons.add("literal_mismatch")
    if not literals and not ineligible:
        reasons.add("literal_missing")
    if reasons:
        if ineligible:
            reasons.update(domain_reasons | {"run_ineligible"})
        return _result("not_established", reasons, bindings)
    if ineligible:
        return _result("not_applicable", domain_reasons | {"run_ineligible"}, bindings)
    return _result(
        "uniform_reproduction_established",
        [],
        bindings,
        next(iter(fingerprints)),
        next(iter(literals)),
    )


OPERATION_ERRORS = frozenset(
    {
        "source_run_changed",
        "source_sha256_mismatch",
        "run_id_mismatch",
        "input_unavailable",
        "invalid_json",
        "unsafe_path",
        "payload_too_large",
        "scorer_failed",
        "identity_failed",
        "isolation_failed",
        "private_write_failed",
        "reevaluation_failed",
        "snapshot_failed",
        "git_source_unavailable",
        "git_source_invalid",
        "historical_literal_unavailable",
        "ambiguous_literal",
        "unsafe_report_directory",
    }
)


DOMAIN_ERRORS = frozenset(
    {
        "holdout_not_authorized",
        "unknown_producer",
        "dirty_or_unknown_provenance",
        "producer_contract_mismatch",
        "unknown_schema",
        "unsupported_operation",
        "unapproved_historical_artifacts",
        "artifact_content_digest_mismatch",
        "artifact_identity_mismatch",
        "artifacts_invalid",
        "manifest_digest_mismatch",
        "document_identity_mismatch",
        "processed_text_mismatch",
        "source_digest_mismatch",
        "case_digest_mismatch",
        "case_unavailable",
        "invalid_population",
        "missing_selected_outcome",
        "insufficient_observations",
        "invalid_run",
        "unexpected_historical_evaluation",
        "invalid_retry_state",
        "invalid_structure",
        "inconsistent_run_state",
        "invalid_historical_evaluation",
        "invalid_pipeline",
        "invalid_commit",
        "invalid_run_id",
        "invalid_outcome",
        "unknown_outcome",
        "invalid_ranking",
        "duplicate_candidate",
        "comparable_mismatch",
        "missing_historical_evaluation",
        "invalid_case_digest",
        "invalid_context",
        "invalid_response",
        "invalid_consistency",
        "invalid_observed_span",
        "observation_scope_mismatch",
        "contradictory_chunk_id",
        "invalid_chunk_id",
        "invalid_artifact_path_or_content",
        "not_eligible",
    }
)
