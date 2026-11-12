"""Execute F04 survivor-equivalent mutations only in disposable source copies.

Usage: venv Python backend/tests/cohort_mutations.py <isolated DB launcher>
Copies backend and pyproject; never edits original code, never commits. Tests must
run serially with other users of the same isolated verification database.
"""

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def main():
    root = Path(__file__).resolve().parents[2]
    launcher = str(Path(sys.argv[1]).resolve())
    mutations = [
        (
            "M01",
            "apps/institutions/cohort_contributions.py",
            "first_user__lt=end",
            "first_user__lte=end",
            [
                "backend/tests/test_cohort_inputs.py::test_exact_upper_cohort_boundary_is_disjoint"
            ],
        ),
        (
            "M07",
            "apps/institutions/cohort_privacy.py",
            '        "coverage_scope": "conditional_on_publication",\n',
            "",
            [
                "backend/tests/test_cohort_closure.py::test_f_gate_only_independent_h_exact_boundary"
            ],
        ),
        (
            "M09",
            "apps/institutions/cohort_contributions.py",
            "category__in=domain.categories",
            "category__in=CATEGORIES",
            [
                "backend/tests/test_cohort_inputs.py::test_theme_outside_authorized_domain_contributes_nothing"
            ],
        ),
        (
            "M10b",
            "apps/institutions/cohort_reporting.py",
            'if family == "T" and not (',
            "if False and not (",
            [
                "backend/tests/test_cohort_closure.py::test_t_writer_each_approval_independently_required"
            ],
        ),
    ]
    mutations += [
        (
            "M07-contract",
            "apps/institutions/cohort_api.py",
            "    def validate(self, attrs):",
            "    def validate(self, attrs):\n        return attrs",
            [
                "backend/tests/test_cohort_closure.py::test_coverage_scope_required_with_coverage"
            ],
        ),
        (
            "M07-width",
            "apps/institutions/cohort_privacy.py",
            "    upper = -(-high * 10000 // 1)",
            '    upper = -(-high * 10000 // 1)\n    if upper-lower > 1500:\n        return {"state": "insufficient_protected_evidence"}',
            [
                "backend/tests/test_cohort_closure.py::test_f_gate_only_independent_h_exact_boundary"
            ],
        ),
    ]
    results = []
    for name, source, before, after, tests in mutations:
        with tempfile.TemporaryDirectory(prefix=f"clarus-f04-{name}-") as directory:
            copied = Path(directory)
            shutil.copytree(
                root / "backend",
                copied / "backend",
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache"),
            )
            shutil.copy2(root / "pyproject.toml", copied / "pyproject.toml")
            target = copied / "backend" / source
            original = target.read_text(encoding="utf-8")
            assert original.count(before) == 1, name
            target.write_text(original.replace(before, after), encoding="utf-8")
            command = [
                sys.executable,
                launcher,
                "-m",
                "pytest",
                *tests,
                "--reuse-db",
                "-q",
                "--tb=short",
            ]
            run = subprocess.run(command, cwd=copied, capture_output=True, text=True)
            # Exit 1 alone is insufficient: require assertion/key evidence and
            # pytest failed summary, not a collection/infra error.
            detected = (
                run.returncode == 1
                and "FAILED " in run.stdout
                and (
                    "AssertionError" in run.stdout
                    or "KeyError" in run.stdout
                    or "E   assert " in run.stdout
                )
                and "ERROR collecting" not in run.stdout
            )
            results.append(
                dict(
                    mutation=name,
                    detected=detected,
                    exit_code=run.returncode,
                    tests=tests,
                    output=run.stdout,
                    stderr=run.stderr,
                )
            )
            print(f"{name}: detected={detected}; exit={run.returncode}", flush=True)
    artifact = root / "docs" / "bk-019-f04-closure-mutations.json"
    artifact.write_text(json.dumps(results, indent=2), encoding="utf-8")
    if not all(row["detected"] for row in results):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
