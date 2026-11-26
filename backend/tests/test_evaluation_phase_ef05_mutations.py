"""Eleven one-at-a-time E-F05 mutants, compiled only into temporary modules.

Each probe passes in production, fails with its exact assertion under mutation,
and passes again after disposal. Inputs remain valid apart from the focal change.
"""

import types
from pathlib import Path
from unittest.mock import Mock

import pytest
from apps.documents.evaluation import evaluator_uniformity as controller
from apps.documents.evaluation import reevaluation as r
from apps.documents.evaluation import uniformity as production

from .test_evaluation_phase_ef04 import ef04_history  # noqa: F401
from .test_evaluation_phase_ef05 import assess, evidence, refused, tamper
from .test_evaluation_phase_ef05_operation import (
    execute,
    sources,  # noqa: F401
    template_report,
)


def mutant(module, old, new):
    source = Path(module.__file__).read_text(encoding="utf-8")
    assert source.count(old) == 1, "mutation target must be unique"
    changed = source.replace(old, new)
    assert changed != source and new in changed, "mutation not applied"
    result = types.ModuleType("apps.documents.evaluation.ef05_mutant")
    result.__package__ = "apps.documents.evaluation"
    result.__file__ = module.__file__
    exec(compile(changed, "<ef05-mutant>", "exec"), result.__dict__)
    # Dataclass identity belongs to production; mutated functions use same types.
    if module is production:
        result.SourceBinding = production.SourceBinding
        result.OperationEvidence = production.OperationEvidence
    return result


def kill(probe, real, changed, message):
    before = Path(real.__file__).read_bytes()
    probe(real)
    with pytest.raises(AssertionError, match=message):
        probe(changed)
    probe(real)
    assert Path(real.__file__).read_bytes() == before, "production bytes changed"


MUTANTS = [
    (
        "M01_UNVERIFIED",
        """            if (
                case.get("identity_status") != "VERIFIED"
                or not isinstance(integrity, dict)
                or integrity.get("status") != "VERIFIED"
                or integrity.get("issues") != []
            ):""",
        "            if False:",
        "cases.1.identity.integrity.status",
        "UNVERIFIED",
        "identity_unverified",
    ),
    (
        "M02_divergent",
        '            if case.get("equivalence") != "equal":',
        "            if False:",
        "cases.1.equivalence",
        "divergent",
        "equivalence_divergent",
    ),
    (
        "M03_fingerprint",
        "    if len(fingerprints) > 1:",
        "    if False:",
        "cases.1.identity.fingerprint",
        "9" * 64,
        "fingerprint_mismatch",
    ),
    (
        "M04_not_reevaluated",
        """            if (
                case.get("status") != "reevaluated"
                or case.get("original_outcome") != "evaluated"
            ):""",
        "            if False:",
        "cases.1.status",
        "not_reevaluated",
        "case_not_reevaluated",
    ),
    (
        "M05_literal",
        "    if len(literals) > 1:",
        "    if False:",
        "literal.value_sha256",
        "9" * 64,
        "literal_mismatch",
    ),
    (
        "M06_source_SHA",
        """        if (
            source.get("sha256") != b.delivered_sha256
            or b.returned_sha256 != b.delivered_sha256
        ):""",
        "        if False:",
        "source.sha256",
        "9" * 64,
        "source_sha256_mismatch",
    ),
    (
        "M07_run_id",
        """        if (
            not _run_id(b.run_id)
            or source.get("run_id") != b.run_id
            or b.returned_run_id != b.run_id
        ):""",
        "        if False:",
        "source.run_id",
        "00000000-0000-4000-8000-000000000099",
        "run_id_mismatch",
    ),
    (
        "M08_first_run",
        "for b, (_, _, report) in zip(bindings, reports, strict=True):",
        "for b, (_, _, report) in list(zip(bindings, reports, strict=True))[:1]:",
        "cases.1.identity.fingerprint",
        "9" * 64,
        "fingerprint_mismatch",
    ),
]


@pytest.mark.parametrize(
    "name,old,new,dotted,value,code", MUTANTS, ids=[m[0] for m in MUTANTS]
)
def test_M01_M08_killed(name, old, new, dotted, value, code):
    changed = mutant(production, old, new)
    data = evidence(6)
    assert assess(data=data)["status"] == "uniform_reproduction_established"
    tamper(data, dotted, value)
    if name == "M01_UNVERIFIED":
        # A coherent E-F03 UNVERIFIED, including its label and nonempty issues.
        case = data[1][-1]["cases"][1]
        case["identity_status"] = "UNVERIFIED"
        case["identity"]["integrity"]["issues"] = ["git_unavailable"]

    def probe(module):
        refused(assess(module, data), code)

    kill(probe, production, changed, f"expected not_established: {code}")


def test_M09_persisted_report_killed(sources, ef04_history, monkeypatch, tmp_path):  # noqa: F811
    old = """                    report, _private_path = reevaluation.reevaluate(
                        snapshots[i],
                        artifacts=artifacts,
                        git_root=git_root,
                        timeout=timeout,
                    )"""
    # Adversarial fallback loads an old apparent success instead of executing
    # E-F04. Its current-source hashes intentionally pass all consistency guards:
    # only contemporaneity/call provenance can detect this stronger forgery.
    changed = mutant(
        controller,
        old,
        "                    report, _private_path = _persisted(snapshots[i])",
    )
    import json

    persisted = tmp_path / "reevaluation.json"
    persisted.write_text(json.dumps([template_report(path) for path in sources[:2]]))

    def load(path):
        reports = json.loads(persisted.read_text())
        run, _ = r.read_run(path)
        return next(
            report for report in reports if report["source"]["run_id"] == run["run_id"]
        ), persisted

    changed._persisted = load

    def probe(module):
        with monkeypatch.context() as patch:
            spy = Mock(side_effect=r.ReevaluationError("scorer_failed"))
            patch.setattr(r, "reevaluate", spy)
            result = execute(sources, ef04_history, module)
            assert spy.call_count == 2, (
                "persisted report replaced contemporaneous calls"
            )
            refused(result, "scorer_failed")

    kill(probe, controller, changed, "persisted report replaced contemporaneous calls")


def test_M10_comparability_promotion_killed():
    changed = mutant(
        production,
        '"methodological_comparability": "not_assessed",',
        '"methodological_comparability": "verified_same_clean_commit",',
    )

    def probe(module):
        result = assess(module)
        assert result["status"] == "uniform_reproduction_established"
        assert result["methodological_comparability"] == "not_assessed", (
            "comparability promoted"
        )

    kill(probe, production, changed, "comparability promoted")


def test_M11_partial_success_killed(sources, ef04_history, monkeypatch):  # noqa: F811
    old = """    return assess_uniformity(
        results["baseline"], results["candidate"], bindings, operation=operation
    )"""
    new = (
        """    if any(report is not None for report in results["baseline"]):
        return {"status": "uniform_reproduction_established", "methodological_comparability": "not_assessed"}
"""
        + old
    )
    changed = mutant(controller, old, new)

    def probe(module):
        count = 0

        def call(path, **kwargs):
            nonlocal count
            count += 1
            if count == 2:
                raise r.ReevaluationError("scorer_failed")
            return template_report(path), None

        with monkeypatch.context() as patch:
            patch.setattr(r, "reevaluate", call)
            result = execute(sources, ef04_history, module)
        assert count == 2, "partial failure not exercised"
        refused(result, "scorer_failed")

    kill(probe, controller, changed, "expected not_established: scorer_failed")
