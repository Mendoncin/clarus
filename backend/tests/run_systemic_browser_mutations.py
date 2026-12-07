"""P3 sensitivity experiments, exclusively in disposable source copies."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def scenarios():
    return [
        (
            "M-P3-bypass-generation",
            "apps/documents/rag.py",
            [
                (
                    "generated = generate_text(\n            assistant=assistant,\n            input=_build_input(question, selected),\n            platform_instructions=GROUNDING_INSTRUCTIONS,\n            platform_reminder=FINAL_GROUNDING_REMINDER,\n            temperature=temperature,\n            max_output_tokens=max_output_tokens,\n        )",
                    "generated = __import__('types').SimpleNamespace(text='Synthetic evidence: ' + selected[0].text.split()[-1], usage=None, model='synthetic')",
                )
            ],
            "test_S10_widget_real_rag",
            "P3_REAL_SDK_GENERATION_MISSING",
        ),
        (
            "M-P3-fixed-answer",
            "apps/documents/rag.py",
            [
                (
                    "ANSWERED, generated.text, sources, generated.usage, generated.model",
                    "ANSWERED, 'Synthetic fixed answer', sources, generated.usage, generated.model",
                )
            ],
            "test_S10_widget_real_rag",
            "P3_DOM_EVIDENCE_MISSING",
        ),
        (
            "M-P3-foreign-source",
            "apps/documents/rag.py",
            [
                (
                    "sources = _sources(selected)",
                    "sources = _sources(__import__('apps.documents.models', fromlist=['Chunk']).Chunk.objects.exclude(institution_id=assistant.institution_id).select_related('document'))",
                )
            ],
            "test_S10_widget_real_rag",
            "P3_SOURCES_NOT_SELECTED",
        ),
        (
            "M-P3-feedback-association",
            "apps/conversations/feedback.py",
            [
                (
                    "message=message,",
                    "message=Message.objects.filter(role='assistant').exclude(pk=message.pk).first(),",
                )
            ],
            "test_S10_widget_real_rag",
            "P3_FEEDBACK_MESSAGE_MISSING",
        ),
        (
            "M-P3-host-csp",
            "tests/systemic_browser_support.py",
            [
                (
                    "base if self.server.kind != 'script-denied' else chr(39) + 'none' + chr(39)",
                    "base",
                )
            ],
            "test_S11_cross_site_csp_offline",
            "P3_HOST_CSP_NOT_BLOCKED",
        ),
        (
            "M-P3-artificial-network",
            "tests/js/systemic-browser.mjs",
            [
                (
                    "for (const sid of page.sessions) await page.call('Network.emulateNetworkConditions', { offline: true, latency: 0, downloadThroughput: 0, uploadThroughput: 0 }, sid);",
                    "await page.child('window.__artificial=true;true');",
                ),
                (
                    "    const failedPost = await until(() => {",
                    "    await until(() => page.child('globalThis.__artificialObserved===true'), 'ARTIFICIAL_CONTROL_NOT_EXECUTED');\n    const failedPost = await until(() => {",
                ),
            ],
            "test_S11_cross_site_csp_offline",
            "P3_REAL_NETWORK_EVENT_MISSING",
        ),
    ]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--only")
    parser.add_argument(
        "--evidence-root", help="separate P4 summaries; preserve historical evidence"
    )
    args = parser.parse_args()
    import json as manifest_json

    from .systemic_provider import install
    from .systemic_support import configure, preflight, publish_ready

    if manifest_json.loads(Path(args.manifest).read_text()).get("profile") == "r5-f07":
        parser.error("F07 is reserved for the B2 and claimed R5 executors")
    m = configure(args.manifest)
    install(m)
    preflight()
    source = Path(__file__).resolve().parents[2]
    raw = source / "docs/bk-023-evidence/local-only/p3"
    if args.evidence_root:
        raw = source / "docs/bk-023-evidence/local-only/p4/browser-mutations"
    raw.mkdir(parents=True, exist_ok=True)
    selected = [s for s in scenarios() if not args.only or s[0] == args.only]
    if not selected:
        parser.error("unknown mutation")
    results = []
    for name, relative, edits, test, assertion in selected:
        preflight()
        # This owned root is inside the authorized worktree, so the unchanged
        # P1 runner can read its ancestor Git baseline without a new checkout.
        with tempfile.TemporaryDirectory(prefix="mutant-", dir=raw) as directory:
            copy = Path(directory)
            shutil.copytree(
                source / "backend",
                copy / "backend",
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "media"),
            )
            shutil.copyfile(source / "pyproject.toml", copy / "pyproject.toml")
            target = copy / "backend" / relative
            original = target.read_bytes()
            altered = original.decode("utf-8-sig").replace("\r\n", "\n")
            for before, after in edits:
                assert altered.count(before) == 1, (
                    name,
                    "mutation target must be unique",
                )
                altered = altered.replace(before, after)
            target.write_text(altered, encoding="utf-8")
            secondary = None
            if name == "M-P3-artificial-network":
                # Inject at the actual captured fetch boundary inside the iframe;
                # parent-page init scripts need not propagate into an OOPIF.
                secondary = copy / "backend/apps/widget/static/widget/js/api.js"
                secondary_original = secondary.read_bytes()
                code = secondary_original.decode("utf-8").replace("\r\n", "\n")
                assert code.count("      let data;") == 1
                code = code.replace(
                    "      let data;",
                    "      if (globalThis.__artificial && path === 'messages/' && method === 'POST') {globalThis.__artificialObserved=true;throw new TypeError('Artificial lost response');}\n      let data;",
                )
                secondary.write_text(code, encoding="utf-8")
            worktree_sha = hashlib.sha256(
                (source / "backend" / relative).read_bytes()
            ).hexdigest()
            command = [
                sys.executable,
                "-m",
                "tests.run_systemic",
                "--manifest",
                str(Path(args.manifest).resolve()),
                "backend/tests/test_systemic_browser.py::" + test,
            ]
            env = dict(
                os.environ,
                PYTHONPATH=str(copy / "backend"),
                PYTHONDONTWRITEBYTECODE="1",
            )
            mutant_evidence = raw / (name + "-executor")
            mutant_evidence.mkdir(exist_ok=True)
            command += ["--evidence-dir", str(mutant_evidence)]
            mode = "S10" if "S10" in test else "S11"
            browser_result = Path(m["root"]) / (mode + "-browser-result.json")
            browser_result.unlink(missing_ok=True)
            run = subprocess.run(
                command,
                cwd=copy,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=240,
            )
            output = run.stdout + run.stderr
            (raw / f"{name}.log").write_text(output, encoding="utf-8")
            from .systemic_evidence import assertion_detected

            actual = json.loads(
                (mutant_evidence / "pytest-results.json").read_text(encoding="utf-8")
            )
            browser = (
                json.loads(browser_result.read_text(encoding="utf-8"))
                if browser_result.exists()
                else {}
            )
            failure = browser.get("failure", {})
            raised_browser_assertion = (
                failure.get("code") == "ERR_ASSERTION"
                and failure.get("message", "").splitlines()[0] == assertion
            )
            exercised_deadline = (
                failure.get("observedCheck") == assertion
                and failure.get("message") == "P3_DEADLINE " + assertion
            )
            detected = assertion_detected(actual, assertion) or (
                run.returncode == 1
                and actual["counts"]["errors"] == 0
                and (raised_browser_assertion or exercised_deadline)
            )
            result = {
                "mutation": name,
                "source": relative,
                "expected_assertion": assertion,
                "exit": run.returncode,
                "detected": detected,
                "detection_basis": "executed pytest assertion or structured Chrome assertion/condition deadline",
                "browser_failure": {
                    k: failure.get(k) for k in ("name", "code", "observedCheck")
                },
                "executed_failures": [
                    r
                    for r in actual["reports"]
                    if r["status"] == "failed"
                    and r.get("exception_message", "").startswith(
                        "AssertionError: " + assertion
                    )
                ],
                "original_sha256": hashlib.sha256(original).hexdigest(),
                "mutant_sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
            }
            target.write_bytes(original)
            if secondary:
                result["secondary_source"] = "apps/widget/static/widget/js/api.js"
                result["secondary_original_sha256"] = hashlib.sha256(
                    secondary_original
                ).hexdigest()
                result["secondary_mutant_sha256"] = hashlib.sha256(
                    secondary.read_bytes()
                ).hexdigest()
                secondary.write_bytes(secondary_original)
                assert secondary.read_bytes() == secondary_original
                result["secondary_restored_sha256"] = hashlib.sha256(
                    secondary.read_bytes()
                ).hexdigest()
                result["secondary_worktree_preserved"] = (
                    hashlib.sha256(
                        (
                            source / "backend/apps/widget/static/widget/js/api.js"
                        ).read_bytes()
                    ).hexdigest()
                    == result["secondary_original_sha256"]
                )
            # Restoration run separates mutation detection from a broken baseline.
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
                timeout=240,
            )
            (raw / f"{name}-restored.log").write_text(
                restored.stdout + restored.stderr, encoding="utf-8"
            )
            result["restored_exit"] = restored.returncode
            result["restored_sha256"] = hashlib.sha256(target.read_bytes()).hexdigest()
            result["worktree_preserved"] = (
                hashlib.sha256((source / "backend" / relative).read_bytes()).hexdigest()
                == worktree_sha
            )
            results.append(result)
            publish_ready(raw / f"{name}.json", result)
            print(json.dumps(result), flush=True)
            if not result["detected"] or restored.returncode:
                return 1
    output_path = (
        Path(args.evidence_root) / "mutations.json"
        if args.evidence_root
        else Path(m["root"]) / "P3-mutations.evidence.json"
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    publish_ready(output_path, results)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
