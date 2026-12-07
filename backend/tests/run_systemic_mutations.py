"""Four P1 mutations in disposable copies; never edits legitimate production."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--package", choices=["P1", "P2", "Remediation"], default="P1")
    parser.add_argument("--only")
    parser.add_argument(
        "--evidence-root", help="separate P4 evidence; preserve historical artifacts"
    )
    args = parser.parse_args()
    import json as manifest_json

    from .systemic_provider import install
    from .systemic_support import configure, preflight

    if manifest_json.loads(Path(args.manifest).read_text()).get("profile") == "r5-f07":
        parser.error("F07 is reserved for the B2 and claimed R5 executors")
    m = configure(args.manifest)
    install(m)
    preflight()
    root = Path(__file__).resolve().parents[2]
    evidence = root / "docs" / "bk-023-evidence"
    if args.package == "P2":
        evidence = evidence / "p2"
    elif args.package == "Remediation":
        evidence = evidence / "p2-remediation"
    if args.evidence_root:
        evidence = Path(args.evidence_root).resolve()
    evidence.mkdir(parents=True, exist_ok=True)
    raw = (
        evidence
        if args.package == "P1"
        else root
        / (
            "docs/bk-023-evidence/local-only/remediation-mutations"
            if args.package == "Remediation"
            else "docs/bk-023-evidence/local-only/p2-mutations"
        )
    )
    if args.evidence_root:
        raw = root / "docs/bk-023-evidence/local-only/p4/mutations" / args.package
    raw.mkdir(parents=True, exist_ok=True)
    scenarios = [
        (
            "M-P1-01",
            "apps/documents/indexing.py",
            [
                (
                    "        institution_id=institution_id,\n        document__institution_id=institution_id,\n",
                    "",
                ),
                (
                    "chunks = chunks.filter(document__assistant_id=assistant_id)",
                    "chunks = chunks",
                ),
            ],
            "test_systemic_isolation.py::test_S03_competitive_isolation[chat]",
            "UNAUTHORIZED_SOURCE",
        ),
        (
            "M-P1-02",
            "apps/documents/indexing.py",
            [
                (
                    "chunks = chunks.filter(document__assistant_id=assistant_id)",
                    "chunks = chunks",
                ),
            ],
            "test_systemic_isolation.py::test_S08_reassign_assistant",
            "UNAUTHORIZED_SOURCE",
        ),
        (
            "M-P1-03",
            "apps/documents/indexing.py",
            [
                (
                    "institution_id=document.institution_id,",
                    "institution_id=Document.objects.exclude(institution_id=document.institution_id).values_list('institution_id', flat=True).first(),",
                ),
            ],
            "test_systemic_pipeline.py::test_S01_pipeline_and_preindex",
            "CHUNK_INSTITUTION_MISMATCH",
        ),
        (
            "M-P1-04",
            "apps/documents/rag.py",
            [
                ("sources = _sources(selected)", "sources = _sources(chunks)"),
            ],
            "test_systemic_isolation.py::test_selected_sources_exclude_raw_candidates",
            "SOURCES_NOT_SELECTED",
        ),
    ]
    if args.package == "P2":
        from .systemic_p2_mutations import P2_SCENARIOS

        scenarios = P2_SCENARIOS
    elif args.package == "Remediation":
        scenarios = [
            (
                "M-R-01",
                "config/observability/jobs.py",
                [('"task.publish_failed"', '"task.published"')],
                "test_systemic_broker.py::test_S20_real_connection_refused",
                "PUBLISH_FAILURE_EVENT_MISSING",
            ),
            (
                "M-R-02-silent",
                "config/observability/jobs.py",
                [('"task.publish_failed"', '"task.published"')],
                "test_systemic_broker.py::test_S21_silent_broker_external_watchdog",
                "SILENT_PUBLISH_EVENT_MISSING",
            ),
            (
                "M-R-03-rejected",
                "config/observability/celery_signals.py",
                [('"task.publish_failed"', '"task.published"')],
                "test_systemic_retry.py::test_S44_retry_republication_broker_failure_diagnostic",
                "RETRY_PUBLICATION_EVENT_MISSING",
            ),
        ]
    if args.only and args.only not in {row[0] for row in scenarios}:
        parser.error("Unknown mutation for selected package")
    summary = evidence / "mutations.json"
    results = json.loads(summary.read_text()) if args.only and summary.exists() else []
    if args.only:
        results = [row for row in results if row["mutation"] != args.only]
    for name, relative, edits, test, assertion in scenarios:
        if args.only and name != args.only:
            continue
        preflight()
        with tempfile.TemporaryDirectory(
            prefix=".bk023-mutant-", dir=root
        ) as directory:
            copy = Path(directory)
            shutil.copytree(
                root / "backend",
                copy / "backend",
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
            )
            shutil.copyfile(root / "pyproject.toml", copy / "pyproject.toml")
            target = copy / "backend" / relative
            original_bytes = target.read_bytes()
            worktree_sha = hashlib.sha256(
                (root / "backend" / relative).read_bytes()
            ).hexdigest()
            original = original_bytes.decode("utf-8-sig").replace("\r\n", "\n")
            altered = original
            for old, new in edits:
                assert altered.count(old) == 1, (name, "mutation target not unique")
                altered = altered.replace(old, new)
            assert original != altered
            target.write_text(altered, encoding="utf-8")
            env = dict(
                os.environ,
                PYTHONPATH=str(copy / "backend"),
                PYTHONDONTWRITEBYTECODE="1",
            )
            command = [
                sys.executable,
                "-m",
                "tests.run_systemic",
                "--manifest",
                str(Path(args.manifest).resolve()),
                "backend/tests/" + test,
            ]
            mutant_evidence = raw / (name + "-executor")
            mutant_evidence.mkdir(exist_ok=True)
            command += ["--evidence-dir", str(mutant_evidence)]
            started = time.monotonic()
            mutant = subprocess.run(
                command,
                cwd=copy,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=300,
            )
            output = mutant.stdout + mutant.stderr
            (raw / (name + ".txt")).write_text(output, encoding="utf-8")
            from .systemic_evidence import assertion_detected

            actual = json.loads(
                (mutant_evidence / "pytest-results.json").read_text(encoding="utf-8")
            )
            detected = assertion_detected(actual, assertion)
            target.write_bytes(original_bytes)
            assert target.read_bytes() == original_bytes
            restored_evidence = raw / (name + "-restored-executor")
            restored_evidence.mkdir(exist_ok=True)
            command[-1] = str(restored_evidence)
            restored = subprocess.run(
                command,
                cwd=copy,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=300,
            )
            (raw / (name + "-restored.txt")).write_text(
                restored.stdout + restored.stderr, encoding="utf-8"
            )
            result = {
                "mutation": name,
                "source": relative,
                "test": test,
                "expected_assertion": assertion,
                "detected": detected,
                "exit": mutant.returncode,
                "restored_exit": restored.returncode,
                "seconds": round(time.monotonic() - started, 2),
                "original_sha256": hashlib.sha256(original_bytes).hexdigest(),
                "restored_sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
                "worktree_preserved": hashlib.sha256(
                    (root / "backend" / relative).read_bytes()
                ).hexdigest()
                == worktree_sha,
                "detection_basis": "actual call-phase AssertionError, not log/source substring",
                "executed_failures": [
                    r for r in actual["reports"] if r["status"] == "failed"
                ],
                "mutant_sha256": hashlib.sha256(altered.encode()).hexdigest(),
                "environment": "owned P1 containers; disposable source copy",
            }
            results.append(result)
            (evidence / "mutations.json").write_text(
                json.dumps(results, indent=2), encoding="utf-8"
            )
            print(json.dumps(result), flush=True)
            if not detected or restored.returncode:
                return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
