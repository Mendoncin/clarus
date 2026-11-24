"""Synthetic, disposable Git sources for E-F03. Never commits in a worktree."""

import copy
import os
import subprocess
import sysconfig
from pathlib import Path

from apps.documents.evaluation import scoring_client as client
from apps.documents.evaluation.scorer_identity_source import LOCAL_FILES

from .ef02_support import ROOT, archive_reference, make_scenario

DEPENDENCIES = Path(sysconfig.get_path("purelib"))


def git(root, *args):
    return (
        subprocess.check_output(
            [
                "git",
                "-c",
                "core.autocrlf=false",
                "-c",
                "commit.gpgsign=false",
                "-c",
                "core.hooksPath=/dev/null",
                "-C",
                str(root),
                *args,
            ],
            stderr=subprocess.PIPE,
            env={
                **os.environ,
                "GIT_AUTHOR_NAME": "EF03 synthetic",
                "GIT_AUTHOR_EMAIL": "ef03@example.invalid",
                "GIT_COMMITTER_NAME": "EF03 synthetic",
                "GIT_COMMITTER_EMAIL": "ef03@example.invalid",
            },
        )
        .decode()
        .strip()
    )


def commit(root, message):
    git(root, "add", ".")
    git(root, "commit", "-m", message)
    value = git(root, "rev-parse", "HEAD")
    print("EF03_COMMIT", value, message)
    return value


def clean_source(target):
    target.mkdir()
    for relative in LOCAL_FILES:
        path = target / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((ROOT / relative).read_bytes().replace(b"\r\n", b"\n"))
    (target / "README.md").write_text(
        "Synthetic provenance fixture.\n", encoding="utf-8"
    )
    (target / "backend/apps/documents/admin.py").write_text(
        "# Not part of scorer.\n", encoding="utf-8"
    )
    git(target, "init", "-q")
    commit(target, "A: synthetic isolated core")
    return target


def clone(source, target):
    git(source, "clone", "--no-hardlinks", "--quiet", str(source), str(target))
    return target


def run_at(root, payload, monkeypatch, **kwargs):
    original = client._command

    def command(executable, cache):
        result = original(executable, cache)
        result[-1] = str(root / "backend/apps/documents/evaluation/scoring_process.py")
        return result

    with monkeypatch.context() as patch:
        patch.setattr(client, "_command", command)
        try:
            return client.run_scoring(copy.deepcopy(payload), **kwargs)
        except client.ScoringProcessError as error:
            print(
                "EF03_CHILD_ERROR",
                error.code,
                error.phase,
                (error.runtime or {}).get("blocked_operations"),
            )
            raise


def payload_fixture(target):
    snapshot = archive_reference(target / "ff07f4b")
    return make_scenario(snapshot, target / "artifacts", 1), snapshot
