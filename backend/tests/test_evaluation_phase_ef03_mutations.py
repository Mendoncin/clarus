"""Fifteen individually executed E-F03 guard mutations; no worktree edits."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from apps.documents.evaluation.scorer_identity_source import LOCAL_FILES

from .ef02_support import ROOT
from .ef03_support import DEPENDENCIES, clone, commit, git
from .test_evaluation_phase_ef03 import ef03_baseline, ef03_clean, ef03_payload  # noqa: F401

IDS = tuple(f"M03-{i:02}" for i in range(1, 16))


@pytest.fixture(scope="session")
def mutation_evidence(ef03_clean, ef03_baseline, tmp_path_factory):  # noqa: F811
    target = tmp_path_factory.mktemp("ef03-mutation-evidence")
    relevant = clone(ef03_clean, target / "C")
    file = relevant / "backend/apps/documents/evaluation/metrics.py"
    file.write_bytes(file.read_bytes() + b"\n# actual C Git blob\n")
    false_commit = commit(relevant, "C: actual relevant provenance difference")
    git(ef03_clean, "fetch", "--quiet", str(relevant), "HEAD")
    irrelevant = clone(ef03_clean, target / "B")
    (irrelevant / "README.md").write_text("Actual irrelevant cross-commit.\n")
    irrelevant_commit = commit(irrelevant, "B: actual irrelevant change")
    dirty = clone(ef03_clean, target / "dirty")
    dirty_file = dirty / "backend/apps/documents/evaluation/metrics.py"
    dirty_file.write_bytes(dirty_file.read_bytes() + b"\n# actual dirty source\n")
    unknown = ef03_clean / "backend/ef03_transient.py"
    # Outside the scorer manifest; adding this synthetic file does not change any
    # provenance precondition of the clean source under test.
    unknown.write_text("EXERCISED = 'EF03'\n")
    value = {
        "identity": ef03_baseline["identity"],
        "root": str(ef03_clean),
        "false_commit": false_commit,
        "irrelevant_commit": irrelevant_commit,
        "dirty_root": str(dirty),
        "unknown_file": str(unknown),
        "unknown_row": {
            "name": "ef03_transient",
            "origin": "local/backend/ef03_transient.py",
            "loaded": False,
            "executed": True,
            "distribution": None,
            "generator": None,
            "execution_origins": ["local/backend/ef03_transient.py"],
            "sha256": __import__("hashlib").sha256(unknown.read_bytes()).hexdigest(),
            "code_digests": [],
            "generated_code": [],
            "category": "unknown",
        },
    }
    file = target / "evidence.json"
    file.write_text(json.dumps(value), encoding="utf-8")
    return file


def run_probe(backend, case, evidence):
    driver = Path(__file__).with_name("ef03_mutation_probe.py")
    return subprocess.run(
        [
            sys.executable,
            "-I",
            "-B",
            str(driver),
            str(backend),
            str(DEPENDENCIES),
            case,
            str(evidence),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=90,
        env={
            k: v
            for k, v in os.environ.items()
            if k.upper() in {"SYSTEMROOT", "WINDIR", "PATH", "TEMP", "TMP"}
        },
    )


def replace_once(path, old, new):
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1, (path.name, old)
    path.write_text(text.replace(old, new), encoding="utf-8")


def mutate(package, case):
    file = package / "scorer_identity.py"
    projection = "    return digest(manifest)\n"
    if case == "M03-01":
        replace_once(
            file,
            '        if category != row["category"] or category == "unknown":',
            "        if False:  # mutant ignores extra modules",
        )
    elif case == "M03-02":
        replace_once(
            file,
            projection,
            '    manifest = {**manifest, "local_components": [c for c in manifest["local_components"] if not c["path"].endswith("/__init__.py")]}\n'
            + projection,
        )
    elif case == "M03-03":
        replace_once(
            file,
            "for name in sorted(set(sys.modules) | set(observed) | set(executed)):",
            'for name in sorted(name for name in set(sys.modules) | set(observed) | set(executed) if name.split(".")[0] in sys.stdlib_module_names or name in {p.removeprefix("backend/").removesuffix(".py").replace("/", ".").removesuffix(".__init__") for p in LOCAL_FILES}):',
        )
    elif case == "M03-04":
        replace_once(
            file,
            "    issues.extend(corroborate_git(components, context))\n    external,",
            "    # mutant: no Git corroboration\n    external,",
        )
    elif case == "M03-05":
        replace_once(
            file,
            projection,
            '    manifest = {**manifest, "external_dependencies": [d for d in manifest["external_dependencies"] if d["role"] != "transitive"]}\n'
            + projection,
        )
    elif case in {"M03-06", "M03-07"}:
        field = "python_version" if case == "M03-06" else "unicode_version"
        replace_once(
            file,
            projection,
            '    manifest = {**manifest, "environment": {k: v for k, v in manifest["environment"].items() if k != '
            + repr(field)
            + "}}\n"
            + projection,
        )
    elif case == "M03-08":
        source = package / "scorer_identity_source.py"
        replace_once(
            source,
            '        elif canonical != current[path]:\n            issues.append("code_dirty")',
            "        elif canonical != current[path]:\n            pass  # mutant ignores dirty source",
        )
    elif case == "M03-09":
        replace_once(
            file,
            '    name, origin = row["name"], row["origin"]',
            '    name, origin = row["name"], row["origin"]\n    if origin.startswith("unknown/"):\n        return "stdlib"',
        )
        # One classification guard, with a coherent forged category as the mutant
        # would produce. The probe requires the unknown component issue itself.
    elif case == "M03-10":
        replace_once(
            file,
            'identity["fingerprint"]\n        != fingerprint(identity["manifest"], identity["provenance"])',
            "False",
        )
    elif case == "M03-11":
        replace_once(
            file,
            "for name in sorted(set(sys.modules) | set(observed) | set(executed)):",
            "for name in sorted(set(sys.modules)):",
        )
    elif case == "M03-12":
        replace_once(
            file,
            projection,
            '    return digest({**manifest, "whole_commit": provenance["commit"]})\n',
        )
    elif case == "M03-13":
        replace_once(
            file,
            '            elif row["code_digests"]:\n                # A stdlib name proves',
            "            elif False:\n                # A stdlib name proves",
        )
    elif case == "M03-14":
        replace_once(
            file,
            "    if unobserved:\n",
            "    if False:  # mutant ignores execution outside the observer\n",
        )
    elif case == "M03-15":
        replace_once(
            package / "scoring_process.py",
            '        and str.__eq__(args[1], "__code__") is True\n',
            "        and False  # mutant ignores in-place code replacement\n",
        )


@pytest.mark.parametrize("case", IDS)
def test_focused_mutation(case, mutation_evidence, tmp_path):
    legitimate = run_probe(ROOT / "backend", case, mutation_evidence)
    assert legitimate.returncode == 0, legitimate.stdout + legitimate.stderr
    assert "LEGITIMATE_GUARD_PASSED:" + case in legitimate.stdout
    for relative in LOCAL_FILES:
        target = tmp_path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / relative, target)
    mutate(tmp_path / "backend/apps/documents/evaluation", case)
    mutant = run_probe(tmp_path / "backend", case, mutation_evidence)
    assert mutant.returncode != 0, "SURVIVED:" + case
    assert "AssertionError:" in mutant.stderr, mutant.stdout + mutant.stderr
    expected = {
        "M03-01": "UNKNOWN_COMPONENT_ACCEPTED",
        "M03-02": "FINGERPRINT_COMPONENT_OMITTED",
        "M03-03": "TRANSIENT_EXECUTION_OMITTED",
        "M03-04": "GIT_CORROBORATION_BYPASSED",
        "M03-05": "FINGERPRINT_COMPONENT_OMITTED",
        "M03-06": "FINGERPRINT_COMPONENT_OMITTED",
        "M03-07": "FINGERPRINT_COMPONENT_OMITTED",
        "M03-08": "DIRTY_GUARD_BYPASSED",
        "M03-09": "UNKNOWN_COMPONENT_ACCEPTED",
        "M03-10": "ROOT_DIGEST_BYPASSED",
        "M03-11": "TRANSIENT_EXECUTION_OMITTED",
        "M03-12": "IRRELEVANT_COMMIT_INVALIDATES_SCORER",
        "M03-13": "STDLIB_CODE_UNBOUND",
        "M03-14": "UNOBSERVED_EXECUTION_ACCEPTED",
        "M03-15": "CODE_REPLACEMENT_ACCEPTED",
    }
    assert expected[case] in mutant.stderr, mutant.stdout + mutant.stderr
    assert "LEGITIMATE_GUARD_PASSED:" not in mutant.stdout
