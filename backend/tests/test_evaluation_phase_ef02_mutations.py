"""Twelve executed, single-policy mutants in disposable source copies only."""

import os
import shutil
import subprocess
import sys

import pytest

from .ef02_support import ROOT, git_directory

TEST = "backend/tests/test_evaluation_phase_ef02.py::"


def run_targets(root, targets):
    environment = dict(os.environ)
    environment["CLARUS_EF02_TEST_GIT_DIR"] = str(git_directory())
    arguments = ["-q", "-x", *[TEST + t for t in targets]]
    driver = (
        "import os,pytest; "
        "os.environ.update(DB_NAME='clarus_ef02_mutation',DB_USER='synthetic',"
        "DB_PASSWORD='synthetic',DB_HOST='127.0.0.1',DB_PORT='1'); "
        "raise SystemExit(pytest.main(" + repr(arguments) + "))"
    )
    return subprocess.run(
        [sys.executable, "-B", "-c", driver],
        cwd=root,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=180,
    )


MUTANTS = {
    "M-01": (["test_pid_modules_and_environment"], "assert"),
    "M-02": (["test_prohibited_module_is_detected[django]"], "DID NOT RAISE"),
    "M-03": (
        [
            "test_process_failures_never_fallback[startup-start_failed]",
            "test_process_failures_never_fallback[timeout-timeout]",
            "test_process_failures_never_fallback[malformed-invalid_output]",
        ],
        "IN_PROCESS_FALLBACK_SENTINEL",
    ),
    "M-04": (["test_golden_complete_evaluation[G-31]"], "evaluation.retrieval"),
    "M-05": (["test_preparation_only_in_child"], "PREPARATION_IN_PARENT_SENTINEL"),
    "M-06": (["test_pid_modules_and_environment"], "operational_boundary_violated"),
    "M-07": (
        ["test_golden_complete_evaluation[G-14]"],
        "evaluation.retrieval.metrics.selection_loss.value",
    ),
    "M-08": (["test_golden_complete_evaluation[G-07]"], "evaluation.retrieval"),
    "M-09": (["test_golden_complete_evaluation[G-30]"], "evaluation.retrieval: keys"),
    "M-10": (["test_golden_complete_evaluation[G-01]"], "ScoringProcessError"),
    "M-11": (
        ["test_golden_complete_evaluation[G-08]"],
        "evaluation.retrieval.groups[0].group_id",
    ),
    "M-12": (
        ["test_golden_complete_evaluation[G-05]"],
        "evaluation.retrieval.metrics.required_coverage_at_ctx.value",
    ),
}


@pytest.fixture(scope="session")
def controls_pass():
    targets = list(dict.fromkeys(t for nodes, _ in MUTANTS.values() for t in nodes))
    result = run_targets(ROOT, targets)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "passed" in result.stdout and "skipped" not in result.stdout


def change(path, old, new):
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1, (path.name, "mutation target must be unique")
    path.write_text(text.replace(old, new), encoding="utf-8")


def mutate(root, identity):
    package = root / "backend/apps/documents/evaluation"
    scoring = package / "scoring.py"
    client = package / "scoring_client.py"
    if identity == "M-01":
        with client.open("a", encoding="utf-8") as output:
            output.write(
                "\ndef run_scoring(payload, **kwargs):\n"
                "    from .scoring import prepare_from_artifacts, score_request\n"
                "    p, pid = prepare_from_artifacts(payload['artifacts'], payload['case_id'])\n"
                "    return {'ok': True, 'evaluation': score_request(payload, p), 'runtime': {'pid': pid}}\n"
            )
    elif identity == "M-02":
        change(package / "scoring_process.py", '"django", "openai",', '"openai",')
    elif identity == "M-03":
        with client.open("a", encoding="utf-8") as output:
            output.write(
                "\n_original_run_scoring = run_scoring\n"
                "def run_scoring(payload, **kwargs):\n"
                "    try:\n"
                "        return _original_run_scoring(payload, **kwargs)\n"
                "    except ScoringProcessError:\n"
                "        from .scoring import score_request\n"
                "        return score_request(payload, None)\n"
            )
    elif identity == "M-04":
        change(
            scoring,
            "        rows = payload[name]\n",
            "        rows = payload[name] or []\n",
        )
    elif identity == "M-05":
        with client.open("a", encoding="utf-8") as output:
            output.write(
                "\n_original_run_scoring = run_scoring\n"
                "def run_scoring(payload, **kwargs):\n"
                "    from .scoring import prepare_from_artifacts\n"
                "    prepare_from_artifacts(payload['artifacts'], payload['case_id'])\n"
                "    return _original_run_scoring(payload, **kwargs)\n"
            )
    elif identity == "M-06":
        change(
            scoring,
            "def score_request(payload, prepared):\n",
            "def score_request(payload, prepared):\n    from apps.documents import rag\n",
        )
    elif identity == "M-07":
        change(
            scoring,
            "    if not comparable:\n",
            "    retrieval['metrics']['selection_loss']['value'] *= -1\n    if not comparable:\n",
        )
    elif identity == "M-08":
        change(
            package / "metrics.py",
            'any(a["value"] for a in alternatives)',
            'all(a["value"] for a in alternatives)',
        )
    elif identity == "M-09":
        change(
            scoring,
            '    return {\n        "retrieval": retrieval,',
            "    retrieval.pop('cross_observation_selection_loss', None)\n    return {\n        \"retrieval\": retrieval,",
        )
    elif identity == "M-10":
        change(
            scoring,
            '        "sources": evaluate_sources(',
            '        "omitted_sources": evaluate_sources(',
        )
    elif identity == "M-11":
        change(
            scoring,
            "    if not comparable:\n",
            "    retrieval['groups'].reverse()\n    if not comparable:\n",
        )
    elif identity == "M-12":
        change(
            scoring,
            "    if not comparable:\n",
            "    retrieval['metrics']['required_coverage_at_ctx']['value'] = round(retrieval['metrics']['required_coverage_at_ctx']['value'], 2)\n    if not comparable:\n",
        )


@pytest.mark.parametrize("identity", tuple(MUTANTS))
def test_mutation_is_killed(identity, controls_pass, tmp_path):
    root = tmp_path / "mutant"
    shutil.copytree(
        ROOT / "backend",
        root / "backend",
        ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"),
    )
    shutil.copyfile(ROOT / "pyproject.toml", root / "pyproject.toml")
    mutate(root, identity)
    targets, diagnostic = MUTANTS[identity]
    # Run each no-fallback scenario independently: -x must not hide timeout or
    # malformed-output sensitivity behind the startup failure.
    for target in targets:
        result = run_targets(root, [target])
        assert result.returncode == 1, result.stdout + result.stderr
        assert "1 failed" in result.stdout, result.stdout + result.stderr
        assert diagnostic in result.stdout, result.stdout + result.stderr
        assert "ERROR at setup" not in result.stdout
    # The original code is never patched/restored; mutants live only under tmp_path.
