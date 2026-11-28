"""Small BK-021 sensitivity probe. One source mutation per disposable copy/run.

Run with the same isolated DB_* environment as pytest; a distinct *_mutations
database namespace is selected. Never uses the source worktree for mutations.
"""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MUTATIONS = [
    (
        "institution_filter",
        "apps/documents/views.py",
        ".filter(institution_id=self.request.user.institution_id)",
        ".all()",
        "test_security_adversarial.py::test_AT01_existing_foreign_resources[get-documents]",
    ),
    (
        "assistant_filter",
        "apps/documents/indexing.py",
        "chunks = chunks.filter(document__assistant_id=assistant_id)",
        "chunks = chunks.all()",
        "test_security_adversarial.py::test_AT02_AT05_provider_boundary[chat]",
    ),
    (
        "ownership",
        "apps/conversations/views.py",
        "institution_id=self.request.user.institution_id, user=self.request.user",
        "institution_id=self.request.user.institution_id",
        "test_security_adversarial.py::test_AT03_conversation_and_feedback_ownership",
    ),
    (
        "admin_throttle",
        "config/admin_site.py",
        'if request.method == "POST":',
        "if False:",
        "test_security_admin.py::test_AU05_admin_excessive_login",
    ),
    (
        "token_revocation",
        "apps/accounts/forms.py",
        "Token.objects.filter(user_id=user.pk).delete()",
        "pass  # mutation: keep old token",
        "test_security_admin.py::test_AU04_real_admin_password_change_revokes_token",
    ),
    (
        "extracted_characters",
        "apps/documents/limits.py",
        "if size > MAX_TEXT_CHARS:",
        "if False:",
        "test_security_documents.py::test_extracted_character_boundary_unicode[2000001]",
    ),
    (
        "chunk_limit",
        "apps/documents/limits.py",
        "if len(chunks) > MAX_DOCUMENT_CHUNKS:",
        "if False:",
        "test_security_documents.py::test_processing_rejects_chunk_count_before_index_dispatch",
    ),
    (
        "pdf_pages",
        "apps/documents/processing.py",
        "if len(reader.pages) > MAX_PDF_PAGES:",
        "if False:",
        "test_security_documents.py::test_pdf_page_boundary[501]",
    ),
    (
        "institution_quota",
        "apps/conversations/turns.py",
        "enforce_institution_ai_limit(conversation.institution_id)",
        "pass  # mutation: omit admission",
        "test_security_abuse.py::test_shared_three_channels_assistants_tenants_no_provider_after_limit",
    ),
    (
        "quota_per_assistant",
        "apps/conversations/turns.py",
        "enforce_institution_ai_limit(conversation.institution_id)",
        "enforce_institution_ai_limit(conversation.assistant_id + 10000000)",
        "test_security_abuse.py::test_shared_three_channels_assistants_tenants_no_provider_after_limit",
    ),
    (
        "widget_session_assistant",
        "apps/widget/views.py",
        "throttle_classes = [WidgetSessionCreationThrottle, WidgetSessionAssistantThrottle]",
        "throttle_classes = [WidgetSessionCreationThrottle]",
        "test_security_abuse.py::test_widget_session_assistant_bucket_survives_ip_rotation",
    ),
    (
        "integration_reads",
        "apps/integrations/views.py",
        "return [MessageReadThrottle()]",
        "return []",
        "test_security_abuse.py::test_integration_conversation_reads_share_throttle_and_preserve_scope",
    ),
    (
        "provider_store",
        "apps/assistants/generation.py",
        '"store": False,',
        '"store": True,',
        "test_security_adversarial.py::test_AT02_AT05_provider_boundary[chat]",
    ),
    (
        "development_fallback",
        "config/celery.py",
        '"config.settings.production"',
        '"config.settings.development"',
        "test_security_admin.py::test_AU06_entrypoint_without_settings_is_never_development[wsgi]",
    ),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    records = []
    env = {
        **os.environ,
        "DJANGO_SETTINGS_MODULE": "config.settings.test",
        "OPENAI_API_KEY": "",
        "PYTHON_DOTENV_DISABLED": "1",
        "DB_NAME": os.environ["DB_NAME"] + "_mutations",
    }
    hashes = {
        name: hashlib.sha256((ROOT / "backend" / name).read_bytes()).hexdigest()
        for _, name, *_ in MUTATIONS
    }
    with tempfile.TemporaryDirectory(prefix="clarus-bk021-mutations-") as directory:
        copy = Path(directory)
        shutil.copytree(
            ROOT / "backend",
            copy / "backend",
            ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"),
        )
        shutil.copy2(ROOT / "pyproject.toml", copy / "pyproject.toml")
        env["PYTHONPATH"] = str(copy / "backend")
        for name, relative, before, after, test in MUTATIONS:
            target = copy / "backend" / relative
            original = target.read_bytes()
            source = original.decode()
            if source.count(before) != 1:
                records.append(
                    {
                        "mutation": name,
                        "status": "NOT APPLIED",
                        "matches": source.count(before),
                    }
                )
                continue
            # Preserve UTF-8 and original newlines even on a Windows cp1252 locale.
            target.write_bytes(source.replace(before, after, 1).encode("utf-8"))
            try:
                result = subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "pytest",
                        "backend/tests/" + test,
                        "--reuse-db",
                        "-xq",
                        "--tb=short",
                    ],
                    cwd=copy,
                    env=env,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=180,
                )
                log = output.parent / ("mutation-" + name + ".txt")
                log.write_text(result.stdout + result.stderr, encoding="utf-8")
                expected = "FAILED backend/tests/" + test.split("[")[0]
                assertion = any(
                    line.startswith(
                        (
                            "E   assert ",
                            "E   AssertionError:",
                            "E   Failed: DID NOT RAISE",
                        )
                    )
                    for line in result.stdout.splitlines()
                )
                detected = (
                    result.returncode == 1
                    and expected in result.stdout
                    and "ERROR " not in result.stdout
                    and assertion
                    and "SyntaxError:" not in result.stdout
                )
                records.append(
                    {
                        "mutation": name,
                        "source": relative,
                        "test": test,
                        "status": "DETECTED" if detected else "SURVIVED OR INVALID RUN",
                        "exit_code": result.returncode,
                        "log": log.name,
                    }
                )
            finally:
                target.write_bytes(original)
                # Prevent same-size/same-second mutations reusing Python bytecode.
                for cached in (copy / "backend").rglob("__pycache__"):
                    shutil.rmtree(cached, ignore_errors=True)
            output.write_text(json.dumps(records, indent=2), encoding="utf-8")
            print(name, records[-1]["status"], flush=True)
    assert all(
        hashlib.sha256((ROOT / "backend" / path).read_bytes()).hexdigest() == digest
        for path, digest in hashes.items()
    ), "Source worktree changed during mutation probes"
    output.write_text(json.dumps(records, indent=2), encoding="utf-8")
    return 0 if all(row["status"] == "DETECTED" for row in records) else 1


if __name__ == "__main__":
    raise SystemExit(main())
