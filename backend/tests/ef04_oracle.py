"""Test-only ff07f4b producer, with actual ReportWriter persistence and offline fakes.

The scorer and E-F04 are never imported here. Expected results are the bytes
persisted by the archived runner, not a reconstructed in-memory envelope.
"""

import json
import os
import socket
import sys
from pathlib import Path


def produce(snapshot, target, fixture_path=None):
    import pytest
    from apps.assistants.generation import GenerationResult, TransientGenerationError
    from apps.documents.evaluation import runner
    from django.conf import settings

    if fixture_path:
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "historical_fixture", fixture_path
        )
        c = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(c)
    else:
        from tests import test_evaluation_phase_c as c

    output = {}
    for mode in (
        ("legacy",)
        if fixture_path
        else (
            "dev36",
            "divergent",
            "insufficient",
            "adversarial",
            "retry",
            "failed",
            "aborted",
            "dry_run",
            "dirty",
            "duplicates",
        )
    ):
        with pytest.MonkeyPatch.context() as patch:
            options = c.options.__wrapped__(target / mode, settings)
            options["limit_cases"] = None if mode == "dev36" else 2
            options["max_attempts"] = 2 if mode == "retry" else 1
            options["dry_run"] = mode == "dry_run"
            corpus = c.corpus.__wrapped__(options)
            index = c.fake_index.__wrapped__(corpus)
            _, search, generate = c.fake_run.__wrapped__(patch, index, settings)
            # The archive has no Git checkout. Explicit synthetic provenance
            # describes the pinned producer; it does not claim an authentic run.
            patch.setattr(
                runner,
                "code_identity",
                lambda: {
                    "commit": "c69298b5df8d380ab27bb9677848541a02670757"
                    if fixture_path
                    else "ff07f4b270c0254d44f657cd40268d360167ebd8",
                    "dirty": mode == "dirty",
                },
            )

            def observed(**kw):
                chunks = [
                    x
                    for x in index.chunks
                    if x.document.assistant_id == kw["assistant_id"]
                ]
                if mode == "insufficient":
                    return []
                if mode == "adversarial":
                    hostile = {
                        d["document_key"]
                        for d in corpus.manifest["documents"]
                        if "canary" in d
                    }
                    docs = {index.documents[key].pk for key in hostile}
                    chunks = [x for x in chunks if x.document_id in docs]
                if mode == "divergent" and kw["limit"] != 20:
                    chunks = list(reversed(chunks))
                if mode == "duplicates" and chunks and kw["limit"] == 20:
                    chunks = [chunks[0], chunks[0], *chunks[1:]]
                return chunks[: kw["limit"]]

            search.side_effect = observed
            if mode in {"retry", "failed"}:
                generate.side_effect = (
                    [
                        TransientGenerationError("fake transient"),
                        GenerationResult("Synthetic retry", "fake", None),
                        GenerationResult("Synthetic retry", "fake", None),
                    ]
                    if mode == "retry"
                    else [
                        TransientGenerationError("fake failed"),
                        GenerationResult("Synthetic after failure", "fake", None),
                    ]
                )
            if mode == "aborted":
                generate.side_effect = ValueError("fake private diagnostic")
            _, path = runner.execute(options)
            persisted = json.loads(path.read_bytes())
            assert persisted["selection"]["selected"] == (36 if mode == "dev36" else 2)
            if mode in {
                "dev36",
                "divergent",
                "insufficient",
                "adversarial",
                "retry",
                "dirty",
            }:
                assert all(r["outcome"] == "evaluated" for r in persisted["cases"]), (
                    mode
                )
            output[mode] = str(path)
    return output


def main():
    snapshot = Path(sys.argv[1]).resolve()
    sys.path.insert(0, str(snapshot / "backend"))
    os.environ.update(
        DJANGO_SETTINGS_MODULE="config.settings.test",
        DB_NAME="clarus_ef04_oracle",
        DB_USER="synthetic",
        DB_PASSWORD="synthetic",
        DB_HOST="127.0.0.1",
        DB_PORT="1",
    )
    import django

    django.setup()
    import openai
    from django.db.backends.base.base import BaseDatabaseWrapper

    def forbidden(*a, **kw):
        raise AssertionError("EF04 historical oracle must remain offline")

    BaseDatabaseWrapper.ensure_connection = forbidden
    openai.OpenAI.__init__ = forbidden
    openai.AsyncOpenAI.__init__ = forbidden
    socket.socket.connect = forbidden
    request = json.loads(sys.stdin.buffer.read())
    result = produce(snapshot, Path(request["target"]), request.get("fixture_path"))
    assert "apps.documents.evaluation.reevaluation" not in sys.modules
    assert "apps.documents.evaluation.scoring" not in sys.modules
    assert "apps.documents.evaluation.scoring_client" not in sys.modules
    assert (
        Path(sys.modules["apps.documents.evaluation.runner"].__file__)
        .resolve()
        .is_relative_to(snapshot)
    )
    sys.stdout.buffer.write(json.dumps(result).encode())


if __name__ == "__main__":
    main()
