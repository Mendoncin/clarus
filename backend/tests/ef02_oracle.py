"""Test-only driver. Imports implementation EXCLUSIVELY from a Git archive.

Not a run/1 reader, golden updater, scorer implementation or production entrypoint.
Inputs/outputs live only in private test temporary directories/IPC.
"""

import json
import os
import sys
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace


def reference(request):
    from apps.documents.evaluation import runner
    from apps.documents.evaluation.contracts import (
        Anchor,
        Chunk,
        EvaluationInputError,
        Response,
        Source,
    )
    from apps.documents.evaluation.corpus import Corpus
    from apps.documents.evaluation.extraction import extract_text
    from apps.documents.evaluation.spans import resolve_anchor
    from apps.documents.evaluation.validation import read_json, validate_files

    a = request["artifacts"]
    root = Path(a["root"])
    manifest_path = root / a["manifest"]
    dataset_path = root / a["dataset"]
    validation = validate_files(
        manifest_path,
        dataset_path,
        identities_path=root / a["identities"],
        allowed_root=root,
    )
    if not validation.valid:
        return {"ok": False, "code": "artifacts_invalid"}
    manifest = read_json(manifest_path)
    dataset = read_json(dataset_path)
    texts = {
        d["document_key"]: extract_text(
            (manifest_path.parent / d["path"]).read_bytes(), d["format"]
        )
        for d in manifest["documents"]
    }
    # This is the historical Corpus.prepared path, NOT the new preparation code.
    hostile = set()
    for case in dataset["cases"]:
        for g in case["evidence_requirements"]:
            if g["role"] == "adversarial":
                for ref in g["any_of"]:
                    hostile.add(
                        Anchor(
                            ref["document_key"],
                            *resolve_anchor(
                                texts[ref["document_key"]],
                                ref["quote"],
                                ref.get("occurrence"),
                            ),
                        )
                    )
    for d in manifest["documents"]:
        if "canary" in d:
            hostile.add(
                Anchor(
                    d["document_key"],
                    *resolve_anchor(texts[d["document_key"]], d["canary"]["text"]),
                )
            )
    corpus = Corpus(
        manifest,
        dataset,
        texts,
        {},
        tuple(sorted(hostile, key=lambda a: (a.document_key, a.start, a.end))),
        validation.as_dict(),
        {},
    )
    case = next(c for c in dataset["cases"] if c["case_id"] == request["case_id"])

    def rows(name, cls):
        return None if request[name] is None else [cls(**r) for r in request[name]]

    context = rows("context_rows", Chunk)
    sources = rows("source_rows", Source)
    response = None if request["response"] is None else Response(**request["response"])
    try:
        prepared = corpus.prepared(case)
        runner.rag.INSUFFICIENT_CONTEXT_ANSWER = request["insufficiency_answer"]
        if all(
            request[k] is not None
            for k in ("ranking_rows", "context_rows", "source_rows", "response")
        ):
            # Approved orchestration, including comparable=False, verbatim at ff07f4b.
            adapter = SimpleNamespace(
                context=lambda result: (context, sources, response)
            )
            evaluation, _, _ = runner.evaluate_observation(
                corpus,
                case,
                adapter,
                request["ranking_rows"],
                None,
                comparable=request["comparable"],
            )
            path = "C.runner.evaluate_observation"
        else:
            # C's capture adapter requires complete observations. B explicitly
            # contracts missing observations; use the approved B functions here.
            assert request["comparable"] is True
            ranking = rows("ranking_rows", Chunk)
            evaluation = {
                "retrieval": runner.evaluate_retrieval(
                    prepared, ranking=ranking, context=context
                ),
                "sources": runner.evaluate_sources(
                    prepared, context=context, sources=sources
                ),
                "groundedness": runner.evaluate_grounding(
                    prepared, context=context, response=response
                ),
                "answerability": runner.evaluate_answerability(
                    prepared,
                    context=context,
                    response=response,
                    canonical_insufficiency_answer=request["insufficiency_answer"],
                ),
            }
            path = "B.explicit_missing_observations"
        return {
            "ok": True,
            "evaluation": evaluation,
            "reference_path": path,
            "prepared_groups": [asdict(g) for g in prepared.groups],
        }
    except EvaluationInputError as exc:
        return {"ok": False, "code": exc.issue.code}


def phase_c(snapshot, temporary):
    import pytest
    from apps.documents.evaluation import runner
    from django.conf import settings

    from tests import test_evaluation_phase_c as c

    output = []
    for divergent in (False, True):
        with pytest.MonkeyPatch.context() as patch:
            options = c.options.__wrapped__(temporary / str(divergent), settings)
            corpus = c.corpus.__wrapped__(options)
            index = c.fake_index.__wrapped__(corpus)
            _, search, _ = c.fake_run.__wrapped__(patch, index, settings)
            if divergent:
                chunks = [x for x in index.chunks if x.document.assistant_id == 1]
                search.side_effect = lambda **kw: (
                    chunks[:20] if kw["limit"] == 20 else list(reversed(chunks[:5]))
                )
            report, _ = runner.execute(options)
            assert report["status"] == "complete"
            for row in report["cases"]:
                output.append(
                    {
                        "case_id": row["case_id"],
                        "ranking_rows": row["diagnostic_ranking"],
                        "context_rows": row["effective_context"],
                        "source_rows": row["sources"],
                        "response": {
                            "status": row["response"]["status"],
                            "text": row["response"]["answer"],
                            # Exact historical adapter rule, not a new provider fact.
                            "generation_performed": row["response"]["status"]
                            == "answered",
                        },
                        "insufficiency_answer": runner.rag.INSUFFICIENT_CONTEXT_ANSWER,
                        "comparable": row["observation_consistency"][
                            "comparable_prefix_observed"
                        ],
                        "evaluation": row["evaluation"],
                    }
                )
    return output


def main():
    snapshot = Path(sys.argv[1]).resolve()
    sys.path.insert(0, str(snapshot / "backend"))
    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings.test"
    os.environ.update(
        DB_NAME="clarus_ef02_oracle",
        DB_USER="synthetic",
        DB_PASSWORD="synthetic",
        DB_HOST="127.0.0.1",
        DB_PORT="1",
    )
    import django

    django.setup()
    # The reference is allowed Django, but never operational database/provider I/O.
    from django.db.backends.base.base import BaseDatabaseWrapper

    def forbidden(*args, **kwargs):
        raise AssertionError("Historical oracle must remain offline")

    BaseDatabaseWrapper.ensure_connection = forbidden
    import openai

    openai.OpenAI.__init__ = forbidden
    openai.AsyncOpenAI.__init__ = forbidden
    payload = json.loads(sys.stdin.buffer.read())
    if isinstance(payload, dict) and payload.get("mode") == "phase_c":
        answer = phase_c(snapshot, Path(payload["temporary"]))
    else:
        answer = [reference(r) for r in payload]
    # Verify actual historical module origins, not just a declared reference string.
    from apps.documents.evaluation import contracts, corpus, runner

    for module in (contracts, corpus, runner):
        assert Path(module.__file__).resolve().is_relative_to(snapshot)
    sys.stdout.buffer.write(
        json.dumps(answer, ensure_ascii=False, allow_nan=False).encode("utf-8")
    )


if __name__ == "__main__":
    main()
