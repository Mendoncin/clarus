"""Execute targeted RR-1b mutations in disposable copies, never in the worktree.

Run with the project Python: python -m tests.f05_rr1b_mutations OUTPUT.json.
Only offline integrity tests run; no database, providers, or production gates.
"""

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
            "bypass_repertoire",
            text,
            "    if any(ch not in PERMITTED and ch not in MARKS for ch in question):",
            "    if False:",
            "forbidden_insertions",
        ),
        (
            "normalize_NFKC_before_raw_validation",
            text,
            "    if any(ch not in PERMITTED and ch not in MARKS for ch in question):",
            '    question = unicodedata.normalize("NFKC", question)\n    if any(ch not in PERMITTED and ch not in MARKS for ch in question):',
            "forbidden_insertions",
        ),
        (
            "permit_braille_blank",
            text,
            "PERMITTED = frozenset(",
            'PERMITTED = frozenset("\\u2800") | frozenset(',
            "forbidden_insertions",
        ),
        (
            "permit_mixed_script_a",
            text,
            "PERMITTED = frozenset(",
            'PERMITTED = frozenset("\\u0430") | frozenset(',
            "forbidden_insertions",
        ),
        (
            "bypass_duplicate_and_visual_checks",
            evaluation,
            "if key in questions:",
            "if False:",
            "seeded_unicode_mutations",
        ),
        (
            "skip_mandatory_preflight",
            evaluation,
            "    policy = validate_corpus(corpus)",
            "    policy = DomainPolicy(None, None, tuple(corpus['domain']['subjects']), tuple(CATEGORIES), datetime.fromisoformat(corpus['domain']['effective_from']))",
            "inflated_attacks",
        ),
        (
            "rewrite_classifier_input",
            evaluation,
            'classify_in_policy(s["question"], policy)',
            'classify_in_policy(question_key(s["question"]), policy)',
            "original_classifier_input",
        ),
        (
            "skip_diversity",
            evaluation,
            None,
            "\ndiversity_preflight = lambda *args, **kwargs: None\n",
            "replication_blocks_statistics or numbered_arithmetic_fixture",
        ),
        (
            "ignore_unicode_version",
            text,
            "if unicodedata.unidata_version != UNICODE_VERSION:",
            "if False:",
            "unicode_version_and_mapping",
        ),
    ]
    results = []
    with tempfile.TemporaryDirectory(prefix="clarus-rr1b-mutations-") as temp:
        target = Path(temp)
        shutil.copytree(
            root / "backend",
            target / "backend",
            ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", "*.pyc"),
        )
        shutil.copy(root / "pyproject.toml", target / "pyproject.toml")
        env = dict(
            os.environ,
            DJANGO_SETTINGS_MODULE="config.settings.test",
            OPENAI_API_KEY="",
            PYTHONPATH=str(target / "backend"),
            DB_NAME="rr1b_offline_unused",
            DB_USER="unused",
            DB_PASSWORD="",
            DB_HOST="127.0.0.1",
            DB_PORT="1",
        )
        cmd = [
            sys.executable,
            "-m",
            "pytest",
            "backend/tests/test_f05_rr1b_integrity.py",
            "-q",
            "--tb=short",
        ]
        baseline = subprocess.run(
            cmd, cwd=target, env=env, capture_output=True, text=True, timeout=120
        )
        if baseline.returncode:
            raise RuntimeError(
                "Mutation baseline failed: " + baseline.stdout + baseline.stderr
            )
        results.append(
            dict(
                mutation="baseline",
                status="PASS",
                summary=baseline.stdout.splitlines()[-1],
            )
        )
        for name, path, old, new, selection in mutations:
            file = target / path
            original = file.read_text(encoding="utf-8")
            changed = original + new if old is None else original.replace(old, new, 1)
            if changed == original:
                raise RuntimeError("Mutation anchor missing: " + name)
            if name == "bypass_repertoire":
                # Bypass both raw and post-NFC repertoire checks. Skipping only
                # one is equivalent under the remaining defense for Greek text.
                changed = changed.replace(
                    "if any(ch not in PERMITTED for ch in text):", "if False:"
                )
            if name == "bypass_duplicate_and_visual_checks":
                changed = changed.replace(
                    'if visual in visuals and visuals[visual] != sample["id"]:',
                    "if False:",
                )
            try:
                file.write_text(changed, encoding="utf-8")
                shutil.rmtree(file.parent / "__pycache__", ignore_errors=True)
                run = subprocess.run(
                    cmd + ["-k", selection],
                    cwd=target,
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=120,
                )
                killed = (
                    run.returncode == 1
                    and " failed" in run.stdout
                    and "ERROR collecting" not in run.stdout
                )
                results.append(
                    dict(
                        mutation=name,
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
