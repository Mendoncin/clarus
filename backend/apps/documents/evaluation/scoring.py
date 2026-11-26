"""Standalone E-F02 preparation/scoring. No runner or operational integration."""

import os
from pathlib import Path

from .answerability import evaluate_answerability
from .contracts import Anchor, Chunk, Response, Source, prepare_case, result
from .digests import corpus_digest, dataset_digest, sha256
from .extraction import extract_text
from .grounding import evaluate_grounding
from .metrics import evaluate_retrieval
from .scoring_protocol import ProtocolError, exact_keys
from .sources import evaluate_sources
from .spans import resolve_anchor
from .validation import (
    adversarial_evidence_groups,
    local_source_path,
    read_json,
    validate_files,
)


def prepare_from_artifacts(artifacts, case_id):
    """Validate A artifacts and prepare INSIDE the fresh scoring interpreter.

    Caller declares the local root/relative files and the expected data identities.
    This does not approve a dataset/baseline or attest the producer.
    """
    root = Path(artifacts["root"]).resolve(strict=True)
    paths = {
        name: local_source_path(root, artifacts[name])
        for name in ("manifest", "dataset", "identities")
    }
    validation = validate_files(
        paths["manifest"],
        paths["dataset"],
        identities_path=paths["identities"],
        allowed_root=root,
    )
    if not validation.valid:
        raise ProtocolError("artifacts_invalid")
    manifest = read_json(paths["manifest"])
    dataset = read_json(paths["dataset"])
    if (
        {k: manifest[k] for k in artifacts["corpus_ref"]} != artifacts["corpus_ref"]
        or {k: dataset[k] for k in artifacts["dataset_ref"]} != artifacts["dataset_ref"]
        or dataset["corpus_ref"] != artifacts["corpus_ref"]
        or manifest["corpus_digest"] != corpus_digest(manifest)
        or dataset["dataset_digest"] != dataset_digest(dataset)
    ):
        raise ProtocolError("artifact_identity_mismatch")
    texts = {}
    for document in manifest["documents"]:
        path = local_source_path(paths["manifest"].parent, document["path"])
        data = path.read_bytes()
        if sha256(data) != document["sha256"]:
            raise ProtocolError("source_changed_after_validation")
        text = extract_text(data, document["format"])
        if sha256(text.encode("utf-8")) != document["processed_text_sha256"]:
            raise ProtocolError("processed_text_mismatch")
        texts[document["document_key"]] = text
    hostile = set()
    for case in dataset["cases"]:
        for group in adversarial_evidence_groups(case["evidence_requirements"]):
            for ref in group["any_of"]:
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
    for document in manifest["documents"]:
        if "canary" in document:
            hostile.add(
                Anchor(
                    document["document_key"],
                    *resolve_anchor(
                        texts[document["document_key"]], document["canary"]["text"]
                    ),
                )
            )
    selected = [c for c in dataset["cases"] if c["case_id"] == case_id]
    if len(selected) != 1 or selected[0]["status"] != "active":
        raise ProtocolError("case_unavailable")
    prepared = prepare_case(
        selected[0],
        manifest=manifest,
        processed_texts=texts,
        corpus_ref=dataset["corpus_ref"],
        adversarial_spans=tuple(
            sorted(hostile, key=lambda a: (a.document_key, a.start, a.end))
        ),
    )
    return prepared, os.getpid()


def score(
    prepared_case,
    ranking_rows,
    context_rows,
    source_rows,
    response,
    insufficiency_answer,
    comparable,
):
    """Same B calls and C divergence rule as ff07f4b, on explicit typed inputs."""
    retrieval = evaluate_retrieval(
        prepared_case, ranking=ranking_rows, context=context_rows
    )
    if not comparable:
        retrieval["cross_observation_selection_loss"] = retrieval["metrics"][
            "selection_loss"
        ]
        retrieval["metrics"]["selection_loss"] = result(
            status="inconclusive", reason="distinct_query_observations_diverged"
        )
    return {
        "retrieval": retrieval,
        "sources": evaluate_sources(
            prepared_case, context=context_rows, sources=source_rows
        ),
        "groundedness": evaluate_grounding(
            prepared_case, context=context_rows, response=response
        ),
        "answerability": evaluate_answerability(
            prepared_case,
            context=context_rows,
            response=response,
            canonical_insufficiency_answer=insufficiency_answer,
        ),
    }


def score_request(payload, prepared):
    """Translate private JSON observations, preserving null versus observed []."""

    def chunks(name):
        rows = payload[name]
        if rows is None:
            return None
        result_rows = []
        for row in rows:
            exact_keys(
                row,
                {"document_key", "start", "end", "text"},
                {"chunk_id", "rank", "score", "embedding_model"}
                if name == "ranking_rows"
                else {"chunk_id", "rank"},
            )
            result_rows.append(
                Chunk(
                    **{
                        k: v
                        for k, v in row.items()
                        if k not in {"score", "embedding_model"}
                    }
                )
            )
        return result_rows

    sources = payload["source_rows"]
    if sources is not None:
        for row in sources:
            exact_keys(
                row, {"document_key"}, {"assistant_key", "institution_key", "chunk_ids"}
            )
        sources = [Source(**row) for row in sources]
    response = None if payload["response"] is None else Response(**payload["response"])
    return score(
        prepared,
        chunks("ranking_rows"),
        chunks("context_rows"),
        sources,
        response,
        payload["insufficiency_answer"],
        payload["comparable"],
    )
