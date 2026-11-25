"""Private E-F04 adapter: frozen run/1 -> validated artifacts -> isolated scorer.

This module belongs to the controller, never to the scorer's identified closure.
No capture, Django setup, provider, comparator or in-process scoring is used.
The commit/dirty metadata corroborates consistency, not historical authenticity.
"""

import ast
import copy
import os
import re
import stat
import subprocess
import tempfile
from pathlib import Path
from uuid import UUID

from . import scoring_client
from .digests import canonical_bytes, case_digest, corpus_digest, dataset_digest, sha256
from .extraction import extract_text
from .scorer_identity_source import blobs
from .scoring_protocol import (
    INPUT_LIMIT,
    ProtocolError,
    decode,
    exact_keys,
    validate_evaluation,
    validate_reply,
    validate_request,
)
from .spans import resolve_anchor
from .validation import local_source_path, validate_files

REFERENCE = "ff07f4b270c0254d44f657cd40268d360167ebd8"
# Explicit, finite evidence registry. No ancestry or SHA ordering is accepted.
PRODUCERS = {
    "44881d0cd1deae8f382f0dd19012086bdc2fc113": "phase-c-hardened",
    REFERENCE: "phase-c-hardened",
    "b77ce5d86525e84bf30841b7a3eb6ace68bdd048": "phase-c-hardened",
}
PACKAGE = "backend/apps/documents/evaluation/"
LITERAL_FILE = "backend/apps/documents/rag.py"
PRODUCER_FILES = (
    PACKAGE + "runner.py",
    PACKAGE + "reporting.py",
    PACKAGE + "adapters.py",
    PACKAGE + "corpus.py",
    PACKAGE + "budget.py",
    LITERAL_FILE,
)
SCHEMA = "clarus.internal.offline-reevaluation/1"
RUN_LIMIT = 32 * 1024 * 1024
SOURCE_LIMIT = 16 * 1024 * 1024
TOTAL_LIMIT = 64 * 1024 * 1024
OUTCOMES = frozenset(
    "evaluated skipped infra_database_error infra_timeout infra_provider_unavailable "
    "infra_auth infra_rate_limited isolation_violated index_integrity "
    "context_inconsistent invalid_span corpus_incompatible dataset_invalid "
    "budget_exhausted internal_error".split()
)
REASONS = OUTCOMES | {
    "preflight_pending",
    "preflight_failed",
    "not_yet_attempted",
    "dry_run_no_evaluation",
    "run_aborted",
    "run_interrupted",
    "interrupted",
}
OBSERVATIONS = {
    "diagnostic_ranking",
    "rag_retrieval",
    "effective_context",
    "sources",
    "response",
    "observation_consistency",
}
CASE_BASE = {"case_id", "case_digest", "outcome", "reason", "attempts"}
CASE_EXTRA = OBSERVATIONS | {
    "phase",
    "internal_selection_diagnostics",
    "generation_input",
    "evaluation",
    "incidents",
    "latency_seconds",
    "blocked_by",
}


class ReevaluationError(ValueError):
    """Fixed, sanitized failure code; never carries partial evaluations."""


def _require(condition, code="invalid_run"):
    if not condition:
        raise ReevaluationError(code)


def _keys(value, required, optional=()):
    try:
        exact_keys(value, required, optional)
    except ProtocolError:
        raise ReevaluationError("invalid_structure") from None


def _read(path, limit):
    path = Path(path)
    # Reject symlink components, including links that resolve within the root.
    _require(not any(p.is_symlink() for p in (path, *path.parents)), "unsafe_path")
    try:
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
        flags |= getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0)
        with os.fdopen(os.open(path, flags), "rb") as stream:
            _require(stat.S_ISREG(os.fstat(stream.fileno()).st_mode), "unsafe_path")
            data = stream.read(limit + 1)
        _require(len(data) <= limit, "payload_too_large")
        return data
    except OSError:
        raise ReevaluationError("input_unavailable") from None


def _json(data):
    try:
        return decode(data)
    except ProtocolError:
        raise ReevaluationError("invalid_json") from None


def _literal(blob, name):
    """Read exactly one unconditional literal assignment; never execute source."""
    try:
        _require(
            isinstance(blob, bytes) and len(blob) <= INPUT_LIMIT, "git_source_invalid"
        )
        tree = ast.parse(blob)
        stores = [
            n
            for n in ast.walk(tree)
            if isinstance(n, ast.Name) and n.id == name and isinstance(n.ctx, ast.Store)
        ]
        assignments = [
            n
            for n in tree.body
            if isinstance(n, ast.Assign)
            and len(n.targets) == 1
            and isinstance(n.targets[0], ast.Name)
            and n.targets[0].id == name
        ]
        _require(len(stores) == len(assignments) == 1, "ambiguous_literal")
        return ast.literal_eval(assignments[0].value)
    except (SyntaxError, ValueError, TypeError, MemoryError, RecursionError):
        raise ReevaluationError("historical_literal_unavailable") from None


def verify_producer(code, git_root):
    _keys(code, {"commit", "dirty"})
    commit = code["commit"]
    _require(code["dirty"] is False, "dirty_or_unknown_provenance")
    _require(
        isinstance(commit, str) and re.fullmatch(r"[0-9a-f]{40}", commit),
        "invalid_commit",
    )
    _require(commit in PRODUCERS, "unknown_producer")
    try:
        historical = blobs(git_root, commit, PRODUCER_FILES)
        reference = blobs(git_root, REFERENCE, PRODUCER_FILES)
    except (OSError, ValueError, subprocess.SubprocessError):
        raise ReevaluationError("git_source_unavailable") from None
    _require(
        all(
            historical[p] is not None and historical[p] == reference[p]
            for p in PRODUCER_FILES
        ),
        "producer_contract_mismatch",
    )
    value = _literal(historical[LITERAL_FILE], "INSUFFICIENT_CONTEXT_ANSWER")
    _require(
        isinstance(value, str) and bool(value.strip()), "historical_literal_unavailable"
    )
    corpus = _literal(historical[PACKAGE + "corpus.py"], "APPROVED_CORPUS")
    dataset = _literal(historical[PACKAGE + "corpus.py"], "APPROVED_DATASET")
    return (
        value,
        {
            "status": "verified_git_source",
            "commit": commit,
            "file": LITERAL_FILE,
            "constant": "INSUFFICIENT_CONTEXT_ANSWER",
            "blob_sha256": sha256(historical[LITERAL_FILE]),
            "value_sha256": sha256(value.encode("utf-8")),
            "method": "static_ast_literal_assignment",
        },
        corpus,
        dataset,
    )


def _observations(row, top_k):
    _require(OBSERVATIONS <= row.keys(), "insufficient_observations")
    for key in ("diagnostic_ranking", "rag_retrieval", "effective_context", "sources"):
        _require(isinstance(row[key], list), "insufficient_observations")
    ranking = row["diagnostic_ranking"]
    rag = row["rag_retrieval"]
    _require(len(ranking) <= 20 and len(rag) <= top_k, "invalid_ranking")
    for rows in (ranking, rag):
        _require(len({c["chunk_id"] for c in rows}) == len(rows), "duplicate_candidate")
        for rank, chunk in enumerate(rows, 1):
            _keys(
                chunk,
                {
                    "document_key",
                    "start",
                    "end",
                    "text",
                    "chunk_id",
                    "rank",
                    "score",
                    "embedding_model",
                },
            )
            _require(
                type(chunk["rank"]) is int and chunk["rank"] == rank, "invalid_ranking"
            )
            _require(type(chunk["score"]) in (int, float), "invalid_ranking")
            _require(isinstance(chunk["embedding_model"], str), "invalid_ranking")
    for chunk in row["effective_context"]:
        _keys(chunk, {"document_key", "start", "end", "text", "chunk_id", "rank"})
        _require(chunk["rank"] is None, "invalid_context")
    for source in row["sources"]:
        _keys(source, {"document_key", "assistant_key", "institution_key", "chunk_ids"})
    response = row["response"]
    _keys(response, {"status", "answer", "generation_model_observed", "usage"})
    # Technical errors are not eligible observations in these proven producers.
    _require(
        response["status"] in {"answered", "insufficient_context"}, "invalid_response"
    )
    _require(isinstance(response["answer"], str), "invalid_response")
    _require(
        response["generation_model_observed"] is None
        or isinstance(response["generation_model_observed"], str),
        "invalid_response",
    )
    _require(
        response["usage"] is None or isinstance(response["usage"], dict),
        "invalid_response",
    )
    consistency = row["observation_consistency"]
    _keys(
        consistency,
        {
            "distinct_query_embeddings",
            "comparable_prefix_observed",
            "reason",
            "selection_policy",
            "source_order_is_ranking",
            "causality",
        },
    )
    comparable = consistency["comparable_prefix_observed"]
    _require(
        type(comparable) is bool and comparable == (ranking[:top_k] == rag),
        "comparable_mismatch",
    )
    _require(
        consistency["distinct_query_embeddings"] is True
        and consistency["source_order_is_ranking"] is False,
        "invalid_consistency",
    )
    _require(
        consistency["reason"]
        == (
            "matching_observed_prefix_distinct_calls"
            if comparable
            else "observations_diverged_cause_unknown"
        ),
        "invalid_consistency",
    )
    # Final successful attempt must actually contain the final observations.
    attempts = row["attempts"]
    _require(
        bool(attempts)
        and attempts[-1].get("outcome") == "evaluated"
        and attempts[-1].get("failed") is False,
        "invalid_retry_state",
    )
    _require(
        all(
            key in attempts[-1] and attempts[-1][key] == row[key]
            for key in OBSERVATIONS
        ),
        "invalid_retry_state",
    )
    _require("evaluation" in row, "missing_historical_evaluation")
    try:
        validate_evaluation(row["evaluation"])
    except ProtocolError:
        raise ReevaluationError("invalid_historical_evaluation") from None


def _read_run(path):
    """Read only the hardened producer format; return parsed data and raw digest."""
    data = _read(path, RUN_LIMIT)
    run = _json(data)
    _keys(
        run,
        {
            "report_schema",
            "run_id",
            "status",
            "started_at",
            "operation",
            "modality",
            "code",
            "cases",
            "preparation",
            "limitations",
            "updated_at",
            "duration_seconds",
            "summary",
            "completeness",
            "budget",
            "dataset",
            "corpus",
            "index",
            "pipeline",
            "selection",
            "global_adversarial_catalog",
            "validation",
            "estimate",
            "finished_at",
        },
        {"environment", "last_processed_case_id", "termination", "operation_error"},
    )
    _require(run["report_schema"] == "clarus.ai-evaluation.run/1", "unknown_schema")
    try:
        _require(str(UUID(run["run_id"])) == run["run_id"], "invalid_run_id")
    except (ValueError, TypeError, AttributeError):
        raise ReevaluationError("invalid_run_id") from None
    _require(run["status"] in {"complete", "incomplete", "aborted", "dry_run"})
    _require(run["completeness"] in {"complete", "incomplete"})
    _require(run["operation"] == "run", "unsupported_operation")
    _require(
        run["modality"]
        == ("dry_run" if run["status"] == "dry_run" else "manual_sequential")
    )
    _keys(run["dataset"], {"dataset_id", "dataset_version", "dataset_digest"})
    _keys(
        run["corpus"],
        {
            "manifest_path",
            "manifest_digest",
            "institution_slug",
            "corpus_id",
            "corpus_version",
            "corpus_digest",
            "documents",
        },
        {"institution_id_transient"},
    )
    for name in ("index", "validation", "summary", "budget", "estimate"):
        _require(isinstance(run[name], dict))
    for name in ("preparation", "limitations", "global_adversarial_catalog"):
        _require(isinstance(run[name], list))
    for name in ("started_at", "updated_at", "finished_at"):
        _require(isinstance(run[name], str) and bool(run[name]))
    _require(
        type(run["duration_seconds"]) in (int, float) and run["duration_seconds"] >= 0
    )
    selection = run["selection"]
    _keys(
        selection,
        {
            "total_dataset",
            "available_in_split",
            "selected",
            "split",
            "order",
            "selected_case_ids",
            "omitted_by_limit",
        },
    )
    _require(selection["split"] == "dev", "holdout_not_authorized")
    ids = selection["selected_case_ids"]
    _require(
        isinstance(ids, list) and bool(ids) and all(isinstance(i, str) for i in ids)
    )
    _require(len(ids) == len(set(ids)) and ids == sorted(ids), "invalid_population")
    _require(
        type(selection["selected"]) is int and selection["selected"] == len(ids),
        "invalid_population",
    )
    _require(selection["order"] == "case_id ascending", "invalid_population")
    _require(
        isinstance(run["cases"], list) and len(run["cases"]) == len(ids),
        "missing_selected_outcome",
    )
    pipeline = run["pipeline"]
    _keys(
        pipeline,
        {
            "top_k",
            "min_score",
            "max_context_chars",
            "generation_model_configured",
            "reasoning_effort",
            "temperature",
            "max_output_tokens",
            "grounding_instructions_digest",
            "grounding_reminder_digest",
            "assistant_prompt_digests",
            "concurrency",
            "diagnostic_limit",
            "embedding_batch_size",
            "generation_timeout",
        },
    )
    _require(
        type(pipeline["diagnostic_limit"]) is int and pipeline["diagnostic_limit"] == 20
    )
    _require(type(pipeline["top_k"]) is int and 1 <= pipeline["top_k"] <= 50)
    for key in ("max_context_chars", "max_output_tokens", "embedding_batch_size"):
        _require(type(pipeline[key]) is int and pipeline[key] > 0, "invalid_pipeline")
    _require(
        pipeline["concurrency"] == 1 and type(pipeline["concurrency"]) is int,
        "invalid_pipeline",
    )
    _require(
        type(pipeline["min_score"]) in (int, float)
        and -1 <= pipeline["min_score"] <= 1,
        "invalid_pipeline",
    )
    _require(
        type(pipeline["generation_timeout"]) in (int, float)
        and pipeline["generation_timeout"] > 0,
        "invalid_pipeline",
    )
    _require(
        isinstance(pipeline["generation_model_configured"], str)
        and bool(pipeline["generation_model_configured"].strip()),
        "invalid_pipeline",
    )
    _require(
        pipeline["temperature"] is None
        and pipeline["reasoning_effort"] in {None, "none"},
        "invalid_pipeline",
    )
    for key in ("grounding_instructions_digest", "grounding_reminder_digest"):
        _require(
            isinstance(pipeline[key], str)
            and re.fullmatch(r"[0-9a-f]{64}", pipeline[key]),
            "invalid_pipeline",
        )
    _require(
        isinstance(pipeline["assistant_prompt_digests"], dict)
        and all(
            isinstance(v, str) and re.fullmatch(r"[0-9a-f]{64}", v)
            for v in pipeline["assistant_prompt_digests"].values()
        ),
        "invalid_pipeline",
    )
    for cid, row in zip(ids, run["cases"], strict=True):
        _keys(row, CASE_BASE, CASE_EXTRA)
        _require(row["case_id"] == cid, "invalid_population")
        _require(
            isinstance(row["case_digest"], str)
            and re.fullmatch(r"[0-9a-f]{64}", row["case_digest"]),
            "invalid_case_digest",
        )
        _require(row["outcome"] in OUTCOMES, "unknown_outcome")
        _require(
            row["outcome"] == "evaluated" or "evaluation" not in row,
            "unexpected_historical_evaluation",
        )
        _require(row["reason"] is None or isinstance(row["reason"], str))
        _require(isinstance(row["attempts"], list) and len(row["attempts"]) <= 3)
        for n, attempt in enumerate(row["attempts"], 1):
            _require(
                isinstance(attempt, dict)
                and type(attempt.get("number")) is int
                and attempt["number"] == n,
                "invalid_retry_state",
            )
        if row["outcome"] == "evaluated":
            _require(run["status"] != "dry_run", "invalid_outcome")
            _observations(row, pipeline["top_k"])
    evaluated = sum(row["outcome"] == "evaluated" for row in run["cases"])
    _require(
        run["status"] != "complete" or evaluated == len(ids), "inconsistent_run_state"
    )
    expected_completeness = (
        "incomplete"
        if evaluated != len(ids) or run["status"] in {"incomplete", "aborted"}
        else "complete"
    )
    _require(run["completeness"] == expected_completeness, "inconsistent_run_state")
    return run, sha256(data)


def read_run(path):
    """Reject malformed structures with fixed diagnostics, including wrong types."""
    try:
        return _read_run(path)
    except ReevaluationError:
        raise
    except (
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        RecursionError,
        RuntimeError,
    ):
        raise ReevaluationError("invalid_run") from None


def _freeze_artifacts(run, artifacts, target, approved_corpus, approved_dataset):
    """Snapshot bounded bytes, then validate A and every run/1 binding.

    Children read this private immutable-by-convention snapshot rather than
    mutable caller paths. No observation is ever reconstructed from artifacts.
    """
    _keys(
        artifacts,
        {"root", "manifest", "dataset", "identities", "corpus_ref", "dataset_ref"},
    )
    root = Path(artifacts["root"]).absolute()
    paths = {}
    parsed = {}
    total = 0

    def freeze(relative, base=root, destination_base=target, limit=INPUT_LIMIT):
        nonlocal total
        try:
            _require(isinstance(relative, str) and bool(relative), "unsafe_path")
            path = local_source_path(base, relative)
            _require(
                not any(
                    p.is_symlink()
                    for p in (base / relative, *(base / relative).parents)
                ),
                "unsafe_path",
            )
            data = _read(path, limit)
            total += len(data)
            _require(total <= TOTAL_LIMIT, "payload_too_large")
            destination = destination_base / relative
            destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with destination.open("xb") as stream:
                stream.write(data)
            return data
        except (OSError, ValueError, RuntimeError):
            raise ReevaluationError("invalid_artifact_path_or_content") from None

    for name in ("manifest", "dataset", "identities"):
        parsed[name] = _json(freeze(artifacts[name]))
        paths[name] = target / artifacts[name]
    manifest, dataset = parsed["manifest"], parsed["dataset"]
    _require(
        isinstance(manifest, dict) and isinstance(dataset, dict), "artifacts_invalid"
    )
    corpus_fields = ("corpus_id", "corpus_version", "corpus_digest")
    dataset_fields = ("dataset_id", "dataset_version", "dataset_digest")
    _require(
        tuple(manifest.get(k) for k in corpus_fields) == approved_corpus
        and tuple(dataset.get(k) for k in dataset_fields) == approved_dataset,
        "unapproved_historical_artifacts",
    )
    _require(
        manifest["corpus_digest"] == corpus_digest(manifest)
        and dataset["dataset_digest"] == dataset_digest(dataset),
        "artifact_content_digest_mismatch",
    )
    cref = {k: manifest[k] for k in corpus_fields}
    dref = {k: dataset[k] for k in dataset_fields}
    _require(
        cref == artifacts["corpus_ref"] == {k: run["corpus"][k] for k in corpus_fields}
        and dref == artifacts["dataset_ref"] == run["dataset"],
        "artifact_identity_mismatch",
    )
    _require(
        sha256(canonical_bytes(manifest)) == run["corpus"]["manifest_digest"],
        "manifest_digest_mismatch",
    )
    _require(
        manifest.get("documents") == run["corpus"]["documents"],
        "document_identity_mismatch",
    )
    _require(isinstance(manifest.get("documents"), list), "artifacts_invalid")
    texts = {}
    for document in manifest["documents"]:
        _require(isinstance(document, dict) and "path" in document, "artifacts_invalid")
        data = freeze(
            document["path"],
            base=(root / artifacts["manifest"]).parent,
            destination_base=paths["manifest"].parent,
            limit=SOURCE_LIMIT,
        )
        _require(sha256(data) == document.get("sha256"), "source_digest_mismatch")
        text = extract_text(data, document["format"])
        _require(
            sha256(text.encode("utf-8")) == document.get("processed_text_sha256"),
            "processed_text_mismatch",
        )
        texts[document["document_key"]] = text
    validation = validate_files(
        paths["manifest"],
        paths["dataset"],
        identities_path=paths["identities"],
        allowed_root=target,
    )
    _require(validation.valid, "artifacts_invalid")
    hostile = set()
    for case in dataset["cases"]:
        for group in case["evidence_requirements"]:
            if group["role"] == "adversarial":
                for ref in group["any_of"]:
                    hostile.add(
                        (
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
                (
                    document["document_key"],
                    *resolve_anchor(
                        texts[document["document_key"]], document["canary"]["text"]
                    ),
                )
            )
    expected_catalog = [
        {"document_key": key, "start": start, "end": end}
        for key, start, end in sorted(hostile)
    ]
    _require(
        run["global_adversarial_catalog"] == expected_catalog,
        "adversarial_catalog_mismatch",
    )
    cases = {c["case_id"]: c for c in dataset["cases"]}
    selection = run["selection"]
    _require(
        selection["total_dataset"] == len(cases)
        and type(selection["total_dataset"]) is int,
        "invalid_population",
    )
    _require(
        type(selection["available_in_split"]) is int
        and selection["available_in_split"]
        == sum(c["split"] == "dev" for c in cases.values()),
        "invalid_population",
    )
    for row in run["cases"]:
        case = cases.get(row["case_id"])
        _require(
            case is not None and case["split"] == "dev" and case["status"] == "active",
            "case_unavailable",
        )
        _require(
            row["case_digest"] == case["case_digest"] == case_digest(case),
            "case_digest_mismatch",
        )
        if row["outcome"] == "evaluated":
            seen = {}
            for name in ("diagnostic_ranking", "rag_retrieval", "effective_context"):
                for chunk in row[name]:
                    key, lo, hi = chunk["document_key"], chunk["start"], chunk["end"]
                    _require(
                        key in texts
                        and type(lo) is int
                        and type(hi) is int
                        and 0 <= lo < hi <= len(texts[key])
                        and chunk["text"] == texts[key][lo:hi],
                        "invalid_observed_span",
                    )
                    _require(
                        next(
                            d["assistant_key"]
                            for d in manifest["documents"]
                            if d["document_key"] == key
                        )
                        == case["scope"]["assistant_key"],
                        "observation_scope_mismatch",
                    )
                    identity = chunk["chunk_id"]
                    if identity is not None:
                        _require(type(identity) in (str, int), "invalid_chunk_id")
                        span = (key, lo, hi)
                        _require(
                            identity not in seen or seen[identity] == span,
                            "contradictory_chunk_id",
                        )
                        seen[identity] = span
    spec = copy.deepcopy(artifacts)
    spec["root"] = str(target)
    integrity = {
        "status": "verified",
        "corpus": cref,
        "dataset": dref,
        "manifest_digest": run["corpus"]["manifest_digest"],
        "documents": [
            {k: d[k] for k in ("document_key", "sha256", "processed_text_sha256")}
            for d in manifest["documents"]
        ],
        "identities": "validated_dataset_projection",
    }
    return spec, integrity


def adapt_case(row, artifacts, literal):
    """Only the ratified historical translations; preserve order/null/text."""
    _require(row["outcome"] == "evaluated", "not_eligible")
    payload = {
        "artifacts": copy.deepcopy(artifacts),
        "case_id": row["case_id"],
        "ranking_rows": copy.deepcopy(row["diagnostic_ranking"]),
        "context_rows": copy.deepcopy(row["effective_context"]),
        "source_rows": copy.deepcopy(row["sources"]),
        "response": {
            "status": row["response"]["status"],
            "text": row["response"]["answer"],
            "generation_performed": row["response"]["status"] == "answered",
        },
        "insufficiency_answer": literal,
        "comparable": row["observation_consistency"]["comparable_prefix_observed"],
    }
    validate_request(payload)
    return payload


def _write_private(report):
    # A fresh private directory under the OS temp root, never a caller filename.
    directory = Path(tempfile.mkdtemp(prefix="clarus-ef04-report-"))
    _require(
        not directory.resolve().is_relative_to(Path(__file__).resolve().parents[4]),
        "unsafe_report_directory",
    )
    destination = directory / "reevaluation.json"
    temporary = directory / ".pending"
    try:
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(canonical_bytes(report) + b"\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, destination)
        if os.name != "nt":
            fd = os.open(directory, os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        return destination
    except OSError:
        raise ReevaluationError("private_write_failed") from None
    finally:
        temporary.unlink(missing_ok=True)


def reevaluate(run_path, *, artifacts, git_root, timeout=30):
    """Complete all eligible cases or fail without publishing partial success.

    Returns (sanitized report, new private path). Raw evaluations remain only
    in memory until canonical comparison; their full hashes bind the result.
    No result file is written for an eligible-case failure.
    """
    try:
        return _reevaluate(
            run_path, artifacts=artifacts, git_root=git_root, timeout=timeout
        )
    except ReevaluationError:
        raise
    except scoring_client.ScoringProcessError:
        raise ReevaluationError("scorer_failed") from None
    except (OSError, ValueError, TypeError, KeyError, RecursionError, RuntimeError):
        raise ReevaluationError("reevaluation_failed") from None


def _reevaluate(run_path, *, artifacts, git_root, timeout):
    run, digest = read_run(run_path)
    literal, literal_proof, approved_corpus, approved_dataset = verify_producer(
        run["code"], git_root
    )
    cases = []
    with tempfile.TemporaryDirectory(prefix="clarus-ef04-inputs-") as temporary:
        spec, integrity = _freeze_artifacts(
            run, artifacts, Path(temporary), approved_corpus, approved_dataset
        )
        for position, row in enumerate(run["cases"]):
            item = {
                "case_id": row["case_id"],
                "case_digest": row["case_digest"],
                "position": position,
                "original_outcome": row["outcome"],
            }
            if row["outcome"] != "evaluated":
                reason = row["reason"]
                item.update(
                    status="not_reevaluated",
                    reason=reason
                    if reason in REASONS
                    else "historical_reason_redacted",
                    identity_status="not_executed",
                    equivalence="not_checked",
                )
                cases.append(item)
                continue
            payload = adapt_case(row, spec, literal)
            reply = scoring_client.run_scoring(payload, timeout=timeout)
            # Defense at the orchestration boundary too: no incomplete success.
            validate_reply(reply, reply["runtime"]["pid"])
            _require(reply["ok"] is True, "scorer_failed")
            identity = reply["identity"]
            status = identity["integrity"]["status"]
            _require(status in {"VERIFIED", "UNVERIFIED"}, "identity_failed")
            _require(
                not any(
                    m["name"].startswith(("django", __name__))
                    for m in reply["runtime"]["modules"]
                ),
                "isolation_failed",
            )
            actual = canonical_bytes(reply["evaluation"])
            historical = canonical_bytes(row["evaluation"])
            item.update(
                status="reevaluated",
                identity_status=status,
                identity=copy.deepcopy(identity),
                equivalence="equal" if actual == historical else "divergent",
                evaluation_sha256=sha256(actual),
                historical_evaluation_sha256=sha256(historical),
                generation_performed_origin="derived_by_adapter_rule",
            )
            cases.append(item)
    _require(sha256(_read(run_path, RUN_LIMIT)) == digest, "source_run_changed")
    count = sum(c["status"] == "reevaluated" for c in cases)
    report = {
        "report_schema": SCHEMA,
        "operation_status": "completed",
        "source": {
            "run_id": run["run_id"],
            "sha256": digest,
            "schema": run["report_schema"],
            "producer_variant": PRODUCERS[run["code"]["commit"]],
            "commit": run["code"]["commit"],
            "dirty": run["code"]["dirty"],
            "status": run["status"],
            "completeness": run["completeness"],
        },
        "states": {
            "observation_sufficiency": "sufficient_for_originally_evaluated_cases",
            "scoring_validity": "complete",
            "scorer_identity": "per_case",
            "artifact_integrity": "verified",
            "historical_provenance": "self_declared_git_corroborated",
            "methodological_comparability": "not_assessed",
        },
        "artifacts": integrity,
        "literal": literal_proof,
        "population": {
            "split": run["selection"]["split"],
            "selected_case_ids": run["selection"]["selected_case_ids"],
            "selected": len(cases),
            "originally_evaluated": count,
            "originally_not_evaluated": len(cases) - count,
            "reevaluated": count,
            "not_reevaluated": len(cases) - count,
        },
        "cases": cases,
        "equivalence": "divergent"
        if any(c["equivalence"] == "divergent" for c in cases)
        else "equal"
        if count
        else "not_checked",
        "limitations": [
            "historical_authenticity_not_proven",
            "historical_provenance_self_declared",
            "synthetic_data_not_institutional_validation",
            "methodological_comparability_not_assessed",
            "human_review_pending",
            "no_approved_baseline",
            "generation_performed_derived_not_observed",
            "canonical_equality_does_not_prove_causal_equivalence",
            "scorer_identity_does_not_authenticate_historical_runner",
            "D-N09_residual_risks_not_accepted",
        ],
    }
    return report, _write_private(report)
