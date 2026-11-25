"""Fourteen original mutations and three C01 controls, in in-memory modules.

Each probe first passes against production, then fails against one mutant.
Neither worktree nor scorer source is modified; no mutant persists on disk.
"""

import copy
import json
import subprocess
import types
from pathlib import Path
from unittest.mock import Mock

import pytest
from apps.documents.evaluation import reevaluation as production
from apps.documents.evaluation.digests import canonical_bytes
from apps.documents.evaluation.scoring_client import ScoringProcessError

from .ef02_support import ROOT, git_directory
from .test_evaluation_phase_ef04 import (
    C01_UNREGISTERED,
    assert_c01_exact_divergence,
    assert_c01_unknown_producer,
    c01_golden,  # noqa: F401
    change,
    ef04_history,  # noqa: F401
    frozen,  # noqa: F401
)


def mutant(old, new):
    source = Path(production.__file__).read_text(encoding="utf-8")
    assert source.count(old) == 1, "Mutation target must be unique"
    module = types.ModuleType("apps.documents.evaluation.reevaluation_mutant")
    module.__package__ = "apps.documents.evaluation"
    module.__file__ = production.__file__
    exec(
        compile(source.replace(old, new), "<isolated-ef04-mutant>", "exec"),
        module.__dict__,
    )
    return module


@pytest.fixture(scope="session")
def ef04_reply(ef04_history):  # noqa: F811
    row = json.loads(ef04_history["paths"]["divergent"].read_bytes())["cases"][0]
    literal, _, _, _ = production.verify_producer(
        {"commit": production.REFERENCE, "dirty": False}, ROOT
    )
    payload = production.adapt_case(row, ef04_history["artifacts"], literal)
    return production.scoring_client.run_scoring(payload)


def kill(probe, mutated):
    probe(production)
    # The assertion describes the violated contract, not a mere nonzero exit.
    with pytest.raises(AssertionError):
        probe(mutated)


@pytest.mark.parametrize("name", ["M01", "M02", "M03", "M04", "M06", "M07"])
def test_adapter_mutants_killed(ef04_history, name):  # noqa: F811
    mode = "insufficient" if name == "M04" else "divergent"
    row = json.loads(ef04_history["paths"][mode].read_bytes())["cases"][0]
    spec = ef04_history["artifacts"]
    if name == "M01":
        old = 'copy.deepcopy(row["diagnostic_ranking"])'
        new = (
            'sorted(copy.deepcopy(row["diagnostic_ranking"]), key=lambda x: x["text"])'
        )

        def probe(module):
            assert (
                module.adapt_case(row, spec, "literal")["ranking_rows"]
                == row["diagnostic_ranking"]
            ), "ranking reordered"
    elif name == "M02":
        old = 'copy.deepcopy(row["diagnostic_ranking"])'
        new = 'copy.deepcopy(row["diagnostic_ranking"][:-1])'

        def probe(module):
            assert (
                module.adapt_case(row, spec, "literal")["ranking_rows"]
                == row["diagnostic_ranking"]
            ), "ranking truncated"
    elif name == "M03":
        old = 'copy.deepcopy(row["effective_context"])'
        new = 'copy.deepcopy(row["effective_context"] or [])'
        row["effective_context"] = None

        def probe(module):
            assert module.adapt_case(row, spec, "literal")["context_rows"] is None, (
                "null became empty"
            )
    elif name == "M04":
        old = 'row["response"]["status"] == "answered",'
        new = "True,  # mutated generation_performed"

        def probe(module):
            assert (
                module.adapt_case(row, spec, "literal")["response"][
                    "generation_performed"
                ]
                is False
            ), "abstention generation rule changed"
    elif name == "M06":
        old = 'row["observation_consistency"]["comparable_prefix_observed"],'
        new = "True,  # mutated comparable"

        def probe(module):
            assert module.adapt_case(row, spec, "literal")["comparable"] is False, (
                "comparable promoted"
            )
    else:
        old = "    validate_request(payload)\n    return payload"
        new = '    payload["selection_trace"] = row["internal_selection_diagnostics"]\n    return payload'

        def probe(module):
            assert "selection_trace" not in module.adapt_case(row, spec, "literal"), (
                "unobserved selection trace forwarded"
            )

    kill(probe, mutant(old, new))


def test_M05_checkout_literal_killed(ef04_history, tmp_path, monkeypatch):  # noqa: F811
    # Stand-in checkout is separate and disposable. All historical bytes still
    # come from the real Git object, not this altered current source.
    original = production.blobs
    monkeypatch.setattr(
        production, "blobs", lambda root, commit, paths: original(ROOT, commit, paths)
    )
    path = tmp_path / production.LITERAL_FILE
    path.parent.mkdir(parents=True)
    path.write_text('INSUFFICIENT_CONTEXT_ANSWER = "CURRENT CHECKOUT SECRET"\n')
    old = '_literal(historical[LITERAL_FILE], "INSUFFICIENT_CONTEXT_ANSWER")'
    new = '_literal((Path(git_root) / LITERAL_FILE).read_bytes(), "INSUFFICIENT_CONTEXT_ANSWER")'
    changed = mutant(old, new)
    monkeypatch.setattr(changed, "blobs", production.blobs)
    expected = production.verify_producer(
        {"commit": production.REFERENCE, "dirty": False}, ROOT
    )[0]

    def probe(module):
        literal = module.verify_producer(
            {"commit": production.REFERENCE, "dirty": False}, tmp_path
        )[0]
        assert literal == expected, "literal came from checkout"

    kill(probe, changed)


def test_M08_failed_attempt_killed(ef04_history, monkeypatch):  # noqa: F811
    old = 'if row["outcome"] != "evaluated":'
    changed = mutant(old, "if False:  # mutant scores failed attempts")
    path = ef04_history["paths"]["aborted"]
    assert all(
        row["outcome"] != "evaluated" for row in json.loads(path.read_bytes())["cases"]
    )

    def probe(module):
        call = Mock(side_effect=AssertionError("must not score"))
        with monkeypatch.context() as patch:
            patch.setattr(module.scoring_client, "run_scoring", call)
            patch.setattr(module, "adapt_case", lambda *a: {})
            patch.setattr(module, "_write_private", lambda *a: None)
            try:
                module.reevaluate(
                    path, artifacts=ef04_history["artifacts"], git_root=ROOT
                )
            except AssertionError:
                pass
        assert call.call_count == 0, "originally failed case was scored"

    kill(probe, changed)


@pytest.mark.parametrize("name", ["M09", "M10"])
def test_digest_mutants_killed(ef04_history, frozen, tmp_path, name):  # noqa: F811
    run, _ = production.read_run(frozen)
    if name == "M09":
        run["cases"][0]["case_digest"] = "0" * 64
        old = 'row["case_digest"] == case["case_digest"] == case_digest(case),'
    else:
        run["corpus"]["manifest_digest"] = "0" * 64
        old = 'sha256(canonical_bytes(manifest)) == run["corpus"]["manifest_digest"],'
    changed = mutant(old, "True,  # ignored digest")
    _, _, corpus, dataset = production.verify_producer(run["code"], ROOT)

    def probe(module):
        directory = tmp_path / ("baseline" if module is production else "mutant")
        directory.mkdir()
        blocked = False
        try:
            module._freeze_artifacts(
                run, ef04_history["artifacts"], directory, corpus, dataset
            )
        except ValueError:
            blocked = True
        assert blocked, "tampered digest was accepted"

    kill(probe, changed)


def test_M11_unverified_promotion_killed(ef04_history, frozen, ef04_reply, monkeypatch):  # noqa: F811
    changed = mutant("identity_status=status,", 'identity_status="VERIFIED",')
    reply = copy.deepcopy(ef04_reply)
    reply["identity"]["integrity"] = {
        "status": "UNVERIFIED",
        "issues": ["git_unavailable"],
    }
    from apps.documents.evaluation.scorer_identity import digest

    reply["identity"]["evidence_digest"] = digest(
        {k: v for k, v in reply["identity"].items() if k != "evidence_digest"}
    )

    def probe(module):
        with monkeypatch.context() as patch:
            patch.setattr(
                module.scoring_client,
                "run_scoring",
                lambda *a, **kw: copy.deepcopy(reply),
            )
            patch.setattr(module, "_write_private", lambda *a: None)
            report, _ = module.reevaluate(
                frozen, artifacts=ef04_history["artifacts"], git_root=ROOT
            )
        assert report["cases"][0]["identity"] == reply["identity"], (
            "identity object changed"
        )
        assert report["cases"][0]["identity_status"] == "UNVERIFIED", (
            "UNVERIFIED promoted"
        )

    kill(probe, changed)


def test_M12_partial_success_killed(ef04_history, frozen, ef04_reply, monkeypatch):  # noqa: F811
    old = "            reply = scoring_client.run_scoring(payload, timeout=timeout)"
    new = (
        "            try:\n                reply = scoring_client.run_scoring(payload, timeout=timeout)\n"
        "            except scoring_client.ScoringProcessError:\n                continue"
    )
    changed = mutant(old, new)

    def probe(module):
        written = Mock()
        blocked = False
        with monkeypatch.context() as patch:
            patch.setattr(
                module.scoring_client,
                "run_scoring",
                Mock(
                    side_effect=[
                        copy.deepcopy(ef04_reply),
                        ScoringProcessError("identity_failed"),
                    ]
                ),
            )
            patch.setattr(module, "_write_private", written)
            try:
                module.reevaluate(
                    frozen, artifacts=ef04_history["artifacts"], git_root=ROOT
                )
            except ValueError:
                blocked = True
        assert blocked and written.call_count == 0, "partial success published"

    kill(probe, changed)


def test_M13_run_immutability_killed(ef04_history, frozen, ef04_reply, monkeypatch):  # noqa: F811
    old = "    return report, _write_private(report)"
    changed = mutant(old, '    Path(run_path).write_bytes(b"mutated")\n' + old)
    before = frozen.read_bytes()

    def probe(module):
        frozen.write_bytes(before)
        with monkeypatch.context() as patch:
            patch.setattr(
                module.scoring_client,
                "run_scoring",
                lambda *a, **kw: copy.deepcopy(ef04_reply),
            )
            patch.setattr(module, "_write_private", lambda *a: None)
            module.reevaluate(
                frozen, artifacts=ef04_history["artifacts"], git_root=ROOT
            )
        assert frozen.read_bytes() == before, "input run was changed"

    kill(probe, changed)


def test_M14_sanitization_killed(ef04_history, frozen, ef04_reply, monkeypatch):  # noqa: F811
    old = "            cases.append(item)\n    _require("
    changed = mutant(
        old, '            item["answer"] = row["response"]["answer"]\n' + old
    )

    def probe(module):
        with monkeypatch.context() as patch:
            patch.setattr(
                module.scoring_client,
                "run_scoring",
                lambda *a, **kw: copy.deepcopy(ef04_reply),
            )
            patch.setattr(module, "_write_private", lambda *a: None)
            report, _ = module.reevaluate(
                frozen, artifacts=ef04_history["artifacts"], git_root=ROOT
            )
        assert "Resposta sintética" not in canonical_bytes(report).decode(), (
            "private answer leaked"
        )

    kill(probe, changed)


def test_M04_abstention_contract_difference(ef04_history):  # noqa: F811
    changed = mutant(
        'row["response"]["status"] == "answered",',
        "True,  # mutated generation_performed",
    )
    row = json.loads(ef04_history["paths"]["insufficient"].read_bytes())["cases"][0]
    literal, _, _, _ = production.verify_producer(
        {"commit": production.REFERENCE, "dirty": False}, ROOT
    )
    old = row["evaluation"]["answerability"]["system_abstention_contract"]
    assert old["value"] is True and old["status"] == "computed"
    baseline = production.scoring_client.run_scoring(
        production.adapt_case(row, ef04_history["artifacts"], literal)
    )
    assert baseline["evaluation"]["answerability"]["system_abstention_contract"] == old
    try:
        mutated = production.scoring_client.run_scoring(
            changed.adapt_case(row, ef04_history["artifacts"], literal)
        )
    except ScoringProcessError as error:
        assert error.code == "invalid_response"
    else:
        assert (
            mutated["evaluation"]["answerability"]["system_abstention_contract"] != old
        )


def test_C01_X2_registry_killed(ef04_history, frozen, monkeypatch):  # noqa: F811
    changed = mutant(
        '_require(commit in PRODUCERS, "unknown_producer")',
        '_require(_descendant(commit), "unknown_producer")',
    )

    def descendant(commit):
        return (
            subprocess.run(
                [
                    "git",
                    "--git-dir",
                    str(git_directory()),
                    "merge-base",
                    "--is-ancestor",
                    "44881d0cd1deae8f382f0dd19012086bdc2fc113",
                    commit,
                ],
                check=False,
            ).returncode
            == 0
        )

    changed._descendant = descendant
    change(frozen, lambda run: run["code"].update(commit=C01_UNREGISTERED))
    assert C01_UNREGISTERED not in production.PRODUCERS
    # Only the registry guard changes. Blob equality, literal, artifact validation
    # and scoring all still execute; the later registry lookup is left intact.
    proof = changed.verify_producer({"commit": C01_UNREGISTERED, "dirty": False}, ROOT)
    assert proof[1]["commit"] == C01_UNREGISTERED
    assert_c01_unknown_producer(production, frozen, ef04_history)
    freeze = Mock(wraps=changed._freeze_artifacts)
    scorer = Mock(wraps=changed.scoring_client.run_scoring)
    writer = Mock()
    with monkeypatch.context() as patch:
        patch.setattr(changed, "_freeze_artifacts", freeze)
        patch.setattr(changed.scoring_client, "run_scoring", scorer)
        patch.setattr(changed, "_write_private", writer)
        with pytest.raises(AssertionError, match="expected unknown_producer, got"):
            assert_c01_unknown_producer(changed, frozen, ef04_history)
    assert freeze.call_count == 1 and scorer.call_count == 2
    writer.assert_not_called()
    assert_c01_unknown_producer(production, frozen, ef04_history)


def test_C01_X5b_answerability_killed(ef04_history, frozen, c01_golden, monkeypatch):  # noqa: F811
    changed = mutant(
        "actual == historical",
        "canonical_bytes({k: v for k, v in _json(actual).items() "
        'if k != "answerability"}) == '
        "canonical_bytes({k: v for k, v in _json(historical).items() "
        'if k != "answerability"})',
    )
    assert_c01_exact_divergence(
        production, frozen, ef04_history, c01_golden, "answerability", monkeypatch
    )
    with pytest.raises(
        AssertionError, match="answerability-only difference missed: equal"
    ):
        assert_c01_exact_divergence(
            changed, frozen, ef04_history, c01_golden, "answerability", monkeypatch
        )
    assert_c01_exact_divergence(
        production, frozen, ef04_history, c01_golden, "answerability", monkeypatch
    )


def test_C01_X5c_tolerance_killed(ef04_history, frozen, c01_golden, monkeypatch):  # noqa: F811
    changed = mutant(
        "actual == historical",
        '_tolerant_equal(reply["evaluation"], row["evaluation"])',
    )

    def tolerant_equal(left, right):
        if type(left) is not type(right):
            return False
        if isinstance(left, dict):
            return left.keys() == right.keys() and all(
                tolerant_equal(left[key], right[key]) for key in left
            )
        if isinstance(left, list):
            return len(left) == len(right) and all(
                tolerant_equal(a, b) for a, b in zip(left, right, strict=True)
            )
        if type(left) is float:
            return abs(left - right) <= 1e-9
        return left == right

    changed._tolerant_equal = tolerant_equal
    assert_c01_exact_divergence(
        production, frozen, ef04_history, c01_golden, "ulp", monkeypatch
    )
    with pytest.raises(AssertionError, match="ulp-only difference missed: equal"):
        assert_c01_exact_divergence(
            changed, frozen, ef04_history, c01_golden, "ulp", monkeypatch
        )
    assert_c01_exact_divergence(
        production, frozen, ef04_history, c01_golden, "ulp", monkeypatch
    )
