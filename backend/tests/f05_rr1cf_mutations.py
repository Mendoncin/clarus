"""Seven required application-level mutations in disposable, offline copies."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def main(output):
    root = Path(__file__).resolve().parents[2]
    evaluation = "backend/apps/conversations/knowledge_gap_evaluation.py"
    text = "backend/apps/conversations/knowledge_gap_evaluation_text.py"
    mutations = [
        (
            "M-C1",
            evaluation,
            [("if effective in effective_questions:", "if False:")],
            "effective_guard_is_required",
        ),
        (
            "M-D1",
            evaluation,
            [
                (
                    "    presentations = {}",
                    "    presentations = {}\n    presentation_counts = {}",
                ),
                (
                    "        if presentation in presentations:",
                    "        presentation_counts[presentation] = presentation_counts.get(presentation, 0) + 1\n        if presentation_counts[presentation] >= 20:",
                ),
            ],
            "single_layer_presentation",
        ),
        (
            "M-E1",
            text,
            [
                (
                    "        tokens = evidence_tokens(presentation_key(key))",
                    "        tokens = evidence_tokens(presentation_key(key))\n        if len(tokens) < 6:\n            continue",
                )
            ],
            "short_lengths_have_no_diversity_exemption",
        ),
        (
            "M-E2",
            text,
            [
                ("short_id = deletions.get(tokens)", "short_id = None"),
                (
                    "prior = exact.get(signature) or deletions.get(signature)",
                    "prior = None",
                ),
            ],
            "single_insertion_deletion",
        ),
        (
            "M-F1",
            text,
            [
                (
                    "canonical_json(metadata) == canonical_json(\n        policy_metadata()\n    )",
                    'canonical_json({k:v for k,v in metadata.items() if k != "policy_version"}) == canonical_json({k:v for k,v in policy_metadata().items() if k != "policy_version"})',
                )
            ],
            "incompatible_field and old_version",
        ),
        (
            "M-F2",
            text,
            [
                (
                    "canonical_json(metadata) == canonical_json(\n        policy_metadata()\n    )",
                    'canonical_json({k:v for k,v in metadata.items() if k != "mapping_sha256"}) == canonical_json({k:v for k,v in policy_metadata().items() if k != "mapping_sha256"})',
                )
            ],
            "incompatible_field and mapping",
        ),
        (
            "M-P1",
            evaluation,
            [
                (
                    "    policy = validate_corpus(corpus)",
                    '    policy = DomainPolicy(None, None, tuple(corpus["domain"]["subjects"]), tuple(CATEGORIES), datetime.fromisoformat(corpus["domain"]["effective_from"]))',
                )
            ],
            "review_attacks_abort_before_statistics",
        ),
    ]
    results = []
    with tempfile.TemporaryDirectory(prefix="clarus-rr1cf-mutations-") as temp:
        target = Path(temp)
        shutil.copytree(
            root / "backend",
            target / "backend",
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache"),
        )
        shutil.copy(root / "pyproject.toml", target / "pyproject.toml")
        env = dict(
            os.environ,
            DJANGO_SETTINGS_MODULE="config.settings.test",
            OPENAI_API_KEY="",
            PYTHONPATH=str(target / "backend"),
            DB_NAME="offline_unused",
            DB_USER="unused",
            DB_PASSWORD="",
            DB_HOST="127.0.0.1",
            DB_PORT="1",
        )
        command = [
            sys.executable,
            "-m",
            "pytest",
            "backend/tests/test_f05_rr1cf_integrity.py",
            "backend/tests/test_f05_rr1cf_evidence.py",
            "-m",
            "not django_db",
            "-q",
            "--tb=short",
        ]
        baseline = subprocess.run(
            command, cwd=target, env=env, capture_output=True, text=True, timeout=180
        )
        if baseline.returncode:
            raise RuntimeError("Baseline failed: " + baseline.stdout + baseline.stderr)
        results.append(
            dict(
                mutation="baseline",
                status="PASS",
                summary=baseline.stdout.splitlines()[-1],
            )
        )
        for name, path, replacements, selection in mutations:
            file = target / path
            original = file.read_text(encoding="utf-8")
            mutant = original
            for old, new in replacements:
                if old not in mutant:
                    raise RuntimeError("Missing mutation anchor: " + name + " " + old)
                mutant = mutant.replace(old, new, 1)
            try:
                file.write_text(mutant, encoding="utf-8")
                shutil.rmtree(file.parent / "__pycache__", ignore_errors=True)
                run = subprocess.run(
                    command + ["-k", selection],
                    cwd=target,
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=180,
                )
                killed = (
                    run.returncode == 1
                    and " failed" in run.stdout
                    and "ERROR collecting" not in run.stdout
                )
                results.append(
                    dict(
                        mutation=name,
                        location=path,
                        changes=[dict(before=a, after=b) for a, b in replacements],
                        targeted_tests=selection,
                        status="KILLED" if killed else "SURVIVED_OR_ERROR",
                        exit_code=run.returncode,
                        summary=run.stdout.splitlines()[-1]
                        if run.stdout
                        else run.stderr[-300:],
                    )
                )
            finally:
                file.write_text(original, encoding="utf-8")
                shutil.rmtree(file.parent / "__pycache__", ignore_errors=True)
    Path(output).write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(results, indent=2))
    return int(any(r["status"] == "SURVIVED_OR_ERROR" for r in results))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
