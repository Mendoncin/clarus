"""BK-020 T09/T10: pure, conservative comparison of existing Phase-C run/1.

No Django, corpus lookup, runner, database or provider imports. Unknown fields
are never evidence. Metadata and I/O live in comparison_io.py.
"""

import math
import re
from collections import defaultdict
from statistics import mean

from .digests import canonical_bytes, sha256

RUN_SCHEMA = "clarus.ai-evaluation.run/1"
COMPARISON_SCHEMA = "clarus.ai-evaluation.comparison/1"
CHANGE_TYPES = ("ingestion", "index", "retrieval", "prompt", "generation", "end_to_end")
FOCUSED_CHANGE_TYPES = frozenset({"retrieval", "index", "ingestion"})
STATES = ("VALID_CONTROLLED", "VALID_END_TO_END", "LIMITED", "INVALID", "UNVERIFIED")
HASH = re.compile(r"[a-f0-9]{64}\Z")
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z")
STATUSES = {
    "computed",
    "not_applicable",
    "inconclusive",
    "human_review_pending",
    "invalid_input",
}
OUTCOMES = {
    "evaluated",
    "skipped",
    "infra_database_error",
    "infra_timeout",
    "infra_provider_unavailable",
    "infra_auth",
    "infra_rate_limited",
    "isolation_violated",
    "index_integrity",
    "context_inconsistent",
    "invalid_span",
    "corpus_incompatible",
    "dataset_invalid",
    "budget_exhausted",
    "internal_error",
}
INCIDENT_CODES = {
    "assistant_cross_tenant",
    "document_outside_manifest",
    "cross_tenant",
    "cross_assistant_or_decoy",
    "document_not_ready",
    "retrieved_document_scope_mismatch",
    "chunk_cross_tenant",
    "chunk_not_authorized",
    "case_assistant_scope_mismatch",
    "rag_scope_changed",
    "document_outside_verified_manifest",
    "ranking_chunk_scope_mismatch",
    "ranking_document_scope_mismatch",
    "source_chunk_not_authorized",
    "non_evaluation_institution",
    "assistant_incompatible",
    "non_evaluation_business_data",
    "foreign_assistant_metadata",
}
# name: dimension, path, preferred direction (None means observation only)
METRICS = {
    "hit_at_5": ("retrieval", "retrieval.metrics.hit_at_5", 1),
    "mrr_at_20": ("retrieval", "retrieval.metrics.mrr_at_20", 1),
    "required_coverage_at_ctx": (
        "context",
        "retrieval.metrics.required_coverage_at_ctx",
        1,
    ),
    "full_coverage_at_ctx": ("context", "retrieval.metrics.full_coverage_at_ctx", 1),
    "selection_loss": ("context", "retrieval.metrics.selection_loss", -1),
    "doc_precision": ("sources", "sources.doc_precision", 1),
    "traceability": ("sources", "sources.traceability", 1),
    "source_context_correspondence": (
        "sources",
        "sources.source_context_correspondence",
        1,
    ),
    "semantic_groundedness": (
        "groundedness",
        "groundedness.semantic_groundedness",
        None,
    ),
    "system_abstention_status": (
        "answerability",
        "answerability.system_abstention_status",
        None,
    ),
    "system_abstention_contract": (
        "answerability",
        "answerability.system_abstention_contract",
        None,
    ),
    "canonical_insufficiency_literal": (
        "answerability",
        "answerability.canonical_insufficiency_literal",
        None,
    ),
    "undue_response": ("answerability", "answerability.undue_response", -1),
    "undue_refusal": ("answerability", "answerability.undue_refusal", -1),
    "empty_response": ("answerability", "answerability.empty_response", None),
    "semantic_behavior": ("answerability", "answerability.semantic_behavior", None),
    "latency_seconds": ("operation", "@latency_seconds", -1),
    "observed_total_tokens": ("operation", "@observed_total_tokens", -1),
    "estimated_tokens": ("operation", "@estimated_tokens", -1),
    "infrastructure_failure": ("operation", "@infrastructure_failure", -1),
}
GROUP_FIELDS = {
    "retrieval": ("top_k", "min_score", "max_context_chars", "diagnostic_limit"),
    "prompt": (
        "grounding_instructions_digest",
        "grounding_reminder_digest",
        "assistant_prompt_digests",
    ),
    "generation": (
        "generation_model_configured",
        "reasoning_effort",
        "temperature",
        "max_output_tokens",
        "generation_timeout",
    ),
}
INDEX_FIELDS = (
    "chunker_digest",
    "embedding_model",
    "embedding_dimensions",
    "chunk_texts_digest",
)
D08_BOOLEANS = frozenset(
    {"retrieval.metrics.hit_at_5", "retrieval.metrics.full_coverage_at_ctx"}
)
D08_FRACTIONS = frozenset(
    {
        "retrieval.metrics.required_coverage_at_ctx",
        "retrieval.metrics.mrr_at_20",
        "sources.doc_precision",
        "sources.precision_on_judged_documents",
        "sources.judgment_coverage",
    }
)
D08_SELECTION_LOSS = "retrieval.metrics.selection_loss"


def validate_metric_domain(path, metric):
    """Check D-08 observations without recalculating or repairing their values."""
    domain = path in D08_BOOLEANS or path in D08_FRACTIONS or path == D08_SELECTION_LOSS
    if not domain:
        return

    def invalid():
        # path is a code-owned metric path, never text from the report.
        raise ComparisonError("Invalid D-08 metric domain: " + path)

    computed = metric["status"] == "computed"
    value = metric.get("value")
    if computed:
        if path in D08_BOOLEANS and type(value) is not bool:
            invalid()
        if path in D08_FRACTIONS and (
            type(value) not in (int, float) or not number(value) or not 0 <= value <= 1
        ):
            invalid()
        if path == D08_SELECTION_LOSS and (type(value) is not int or value < 0):
            invalid()
    for key in ("numerator", "denominator"):
        if key in metric and (type(metric[key]) is not int or metric[key] < 0):
            invalid()
    numerator, denominator = metric.get("numerator"), metric.get("denominator")
    if numerator is not None and denominator is not None and numerator > denominator:
        invalid()
    if computed and denominator == 0 and path != D08_SELECTION_LOSS:
        invalid()
    # Selection loss is a count: zero with zero eligible groups is legitimate.
    if computed and path == D08_SELECTION_LOSS:
        if numerator is not None and numerator != value:
            invalid()
        if denominator is not None and value > denominator:
            invalid()


def metric_interpretation_allowed(
    change_type,
    dimension,
    technical,
    *,
    baseline_runs,
    candidate_runs,
    required_runs,
    blocking_conditions,
):
    """Return the single interpretation decision used by every metric consumer.

    Overall generation repetition/contradiction blockers are handled here by
    dimension, so they cannot either escape the gate or disable retrieval/context
    solely because generation lacks observations. All other approved evidence
    limitations apply before any interpreted direction or T10 record is built.
    """
    technical_status = technical["status"]
    dimension_requires_generation = dimension not in {"retrieval", "context"}
    minimum = required_runs if dimension_requires_generation else 1
    reasons = set(blocking_conditions) - {
        "insufficient_independent_repetitions",
        "experimental_declaration_contradiction",
        "source_documents_changed",
    }
    if not (technical_status != "INVALID"):
        reasons.add("source_documents_changed")
    if technical["evaluator_compatibility"]["status"] != "verified_same_clean_commit":
        reasons.add("evaluator_compatibility_unverified")
    if dimension_requires_generation:
        if change_type in FOCUSED_CHANGE_TYPES:
            reasons.add("noncausal_observation_only")
        if technical["contradictions"]:
            reasons.add("experimental_declaration_contradiction")
    if baseline_runs < minimum or candidate_runs < minimum:
        reasons.add("insufficient_independent_repetitions")
    return {
        "allowed": not reasons,
        "reasons": sorted(reasons),
        "required_baseline_runs": minimum,
        "required_candidate_runs": minimum,
        "actual_baseline_runs": baseline_runs,
        "actual_candidate_runs": candidate_runs,
    }


class ComparisonError(ValueError):
    """Controlled error; messages contain no input values or local paths."""


def digest(value):
    return sha256(canonical_bytes(value))


def get(value, path):
    for key in path.split("."):
        if not isinstance(value, dict) or key not in value:
            return None
        value = value[key]
    return value


def number(value):
    try:
        return type(value) in (int, float, bool) and math.isfinite(value)
    except OverflowError:
        return False


def identifier(value):
    return isinstance(value, str) and ID.fullmatch(value) is not None


def validate_run(run):
    """Validate consumed run/1 structure, without extending its contract.

    Early incomplete checkpoints legitimately lack provenance/selection. They
    remain visible but ineligible. Missing optional evidence is not fabricated.
    """
    if not isinstance(run, dict) or run.get("report_schema") != RUN_SCHEMA:
        raise ComparisonError("Unsupported run schema")
    if not identifier(run.get("run_id")) or run.get("status") not in {
        "complete",
        "incomplete",
        "aborted",
        "dry_run",
    }:
        raise ComparisonError("Invalid run identity or status")
    try:
        canonical_bytes(run)
    except (ValueError, TypeError, UnicodeError, RecursionError):
        raise ComparisonError("Invalid JSON values") from None

    def json_types(value):
        if type(value) in (int, float) and not number(value):
            raise ComparisonError("Nonfinite JSON number")
        if type(value) in (str, int, float, bool, type(None)):
            return
        if isinstance(value, list):
            for item in value:
                json_types(item)
            return
        if isinstance(value, dict) and all(isinstance(k, str) for k in value):
            for item in value.values():
                json_types(item)
            return
        raise ComparisonError("Invalid JSON type")

    json_types(run)
    for name in (
        "code",
        "dataset",
        "corpus",
        "index",
        "pipeline",
        "selection",
        "validation",
    ):
        if name in run and not isinstance(run[name], dict):
            raise ComparisonError("Invalid run object type")
    code = run.get("code", {})
    if code.get("dirty") is not None and type(code["dirty"]) is not bool:
        raise ComparisonError("Invalid code dirty flag")
    if code.get("commit") is not None and (
        not isinstance(code["commit"], str)
        or re.fullmatch(r"[a-f0-9]{40,64}", code["commit"]) is None
    ):
        raise ComparisonError("Invalid commit identity")
    dataset = run.get("dataset", {})
    for key in ("dataset_id", "dataset_version", "dataset_digest"):
        if key in dataset and (not isinstance(dataset[key], str) or not dataset[key]):
            raise ComparisonError("Invalid dataset identity")
    if "dataset_digest" in dataset and not HASH.fullmatch(dataset["dataset_digest"]):
        raise ComparisonError("Invalid dataset digest")
    index = run.get("index", {})
    pipeline = run.get("pipeline", {})
    for key in ("chunker_digest", "chunk_texts_digest"):
        if key in index and (
            not isinstance(index[key], str) or not HASH.fullmatch(index[key])
        ):
            raise ComparisonError("Invalid index digest")
    for data, key in (
        (index, "embedding_model"),
        (pipeline, "generation_model_configured"),
    ):
        if key in data and (not isinstance(data[key], str) or not data[key].strip()):
            raise ComparisonError("Invalid model identity")
    for data, keys in (
        (index, ("embedding_dimensions",)),
        (
            pipeline,
            (
                "top_k",
                "max_context_chars",
                "diagnostic_limit",
                "max_output_tokens",
                "concurrency",
                "embedding_batch_size",
            ),
        ),
    ):
        for key in keys:
            if key in data and (type(data[key]) is not int or data[key] <= 0):
                raise ComparisonError("Invalid integer configuration")
    for key in ("min_score", "generation_timeout", "temperature"):
        if (
            key in pipeline
            and pipeline[key] is not None
            and (type(pipeline[key]) not in (int, float) or not number(pipeline[key]))
        ):
            raise ComparisonError("Invalid numeric configuration")
    for key in ("grounding_instructions_digest", "grounding_reminder_digest"):
        if key in pipeline and (
            not isinstance(pipeline[key], str) or not HASH.fullmatch(pipeline[key])
        ):
            raise ComparisonError("Invalid prompt digest")
    prompts = pipeline.get("assistant_prompt_digests")
    if prompts is not None and (
        not isinstance(prompts, dict)
        or any(
            not identifier(k) or not isinstance(v, str) or not HASH.fullmatch(v)
            for k, v in prompts.items()
        )
    ):
        raise ComparisonError("Invalid assistant prompt identity")
    if not isinstance(run.get("cases", []), list):
        raise ComparisonError("Invalid cases")
    seen = set()
    for case in run.get("cases", []):
        if (
            not isinstance(case, dict)
            or not identifier(case.get("case_id"))
            or case["case_id"] in seen
        ):
            raise ComparisonError("Invalid or duplicate case identity")
        seen.add(case["case_id"])
        if not isinstance(case.get("case_digest"), str) or not HASH.fullmatch(
            case["case_digest"]
        ):
            raise ComparisonError("Invalid case digest")
        if case.get("outcome") not in OUTCOMES or not isinstance(
            case.get("attempts", []), list
        ):
            raise ComparisonError("Invalid case outcome or attempts")
        for attempt in case.get("attempts", []):
            if not isinstance(attempt, dict):
                raise ComparisonError("Invalid attempt")
        evaluation = case.get("evaluation")
        if evaluation is not None:
            if not isinstance(evaluation, dict):
                raise ComparisonError("Invalid evaluation")
            for dimension in ("retrieval", "sources", "groundedness", "answerability"):
                if dimension in evaluation and not isinstance(
                    evaluation[dimension], dict
                ):
                    raise ComparisonError("Invalid evaluation dimension")
            for collection in ("required_facts", "forbidden_claims", "canaries"):
                items = get(evaluation, "groundedness." + collection)
                if items is not None and (
                    not isinstance(items, list)
                    or any(not isinstance(i, dict) for i in items)
                ):
                    raise ComparisonError("Invalid literal diagnostics")
                for item in items or []:
                    for field in ("literal_check", "context_evidence_available"):
                        if field in item:
                            m = item[field]
                            if (
                                not isinstance(m, dict)
                                or m.get("status") not in STATUSES
                                or (
                                    m["status"] != "computed"
                                    and m.get("value") is not None
                                )
                            ):
                                raise ComparisonError("Invalid literal metric")
            paths = {path for _, path, _ in METRICS.values()} | D08_FRACTIONS
            for path in sorted(paths):
                if path.startswith("@"):
                    continue
                metric = get(evaluation, path)
                if metric is None:
                    continue
                if not isinstance(metric, dict) or metric.get("status") not in STATUSES:
                    raise ComparisonError("Invalid metric state")
                value = metric.get("value")
                validate_metric_domain(path, metric)
                if (
                    metric["status"] == "computed"
                    and not number(value)
                    and path != "answerability.semantic_behavior"
                ):
                    raise ComparisonError("Invalid computed metric value")
                if metric["status"] != "computed" and value is not None:
                    raise ComparisonError("Noncomputed metric has a value")
                if type(value) is float and not math.isfinite(value):
                    raise ComparisonError("Nonfinite metric")
                for key in ("numerator", "denominator"):
                    if key in metric and (
                        type(metric[key]) not in (int, float)
                        or not math.isfinite(metric[key])
                        or metric[key] < 0
                    ):
                        raise ComparisonError("Invalid metric counts")
        if (
            "response" in case
            and case["response"] is not None
            and not isinstance(case["response"], dict)
        ):
            raise ComparisonError("Invalid response observation")
        for attempt in case.get("attempts", []):
            calls = attempt.get("provider_calls", [])
            if not isinstance(calls, list) or any(
                not isinstance(c, dict) for c in calls
            ):
                raise ComparisonError("Invalid usage observations")
            if attempt.get("incidents") is not None and (
                not isinstance(attempt["incidents"], list)
                or any(not isinstance(i, dict) for i in attempt["incidents"])
            ):
                raise ComparisonError("Invalid attempt incidents")
        if not isinstance(case.get("incidents", []), list):
            raise ComparisonError("Invalid incident collection")
        for record in [case] + case.get("attempts", []):
            for incident in record.get("incidents") or []:
                if not isinstance(incident, dict) or (
                    "type" in incident and not isinstance(incident["type"], str)
                ):
                    raise ComparisonError("Invalid incident code")
        if "latency_seconds" in case and (
            type(case["latency_seconds"]) not in (int, float)
            or not number(case["latency_seconds"])
            or case["latency_seconds"] < 0
        ):
            raise ComparisonError("Invalid latency observation")
        for field in ("incidents",):
            if not isinstance(case.get(field, []), list) or any(
                not isinstance(i, dict) for i in case.get(field, [])
            ):
                raise ComparisonError("Invalid incidents")
    documents = run.get("corpus", {}).get("documents", [])
    if not isinstance(documents, list):
        raise ComparisonError("Invalid documents")
    keys = set()
    for doc in documents:
        if (
            not isinstance(doc, dict)
            or not identifier(doc.get("document_key"))
            or doc["document_key"] in keys
        ):
            raise ComparisonError("Invalid or duplicate document identity")
        keys.add(doc["document_key"])
        for field in ("sha256", "processed_text_sha256"):
            if field in doc and (
                not isinstance(doc[field], str) or not HASH.fullmatch(doc[field])
            ):
                raise ComparisonError("Invalid document hash")
    operation_error = run.get("operation_error")
    if operation_error is not None:
        if (
            not isinstance(operation_error, dict)
            or operation_error.get("outcome") not in OUTCOMES
        ):
            raise ComparisonError("Invalid operation error")
        if "incident" in operation_error and not isinstance(
            operation_error["incident"], dict
        ):
            raise ComparisonError("Invalid operation incident")
    if operation_error and isinstance(operation_error.get("incident"), dict):
        code = operation_error["incident"].get("type")
        if code is not None and not isinstance(code, str):
            raise ComparisonError("Invalid operation incident code")
    files = run.get("index", {}).get("files")
    if files is not None:
        if not isinstance(files, dict) or any(
            not isinstance(v, dict) for v in files.values()
        ):
            raise ComparisonError("Invalid index files")
        if documents and set(files) != {d["document_key"] for d in documents}:
            raise ComparisonError("Corpus and index document identities disagree")
        for values in files.values():
            for field in ("sha256", "processed_text_sha256"):
                if field in values and (
                    not isinstance(values[field], str)
                    or not HASH.fullmatch(values[field])
                ):
                    raise ComparisonError("Invalid index document hash")
        for d in documents:
            for field in ("sha256", "processed_text_sha256"):
                if (
                    field in d
                    and field in files.get(d["document_key"], {})
                    and files[d["document_key"]][field] != d[field]
                ):
                    raise ComparisonError("Corpus and index hashes disagree")
    selection = run.get("selection", {})
    if selection:
        ids = selection.get("selected_case_ids")
        if (
            selection.get("split") not in {"dev", "holdout", "all"}
            or not isinstance(ids, list)
            or any(not identifier(i) for i in ids)
            or len(set(ids)) != len(ids)
        ):
            raise ComparisonError("Invalid case selection")
        if run.get("operation") == "run" and set(ids) != seen:
            raise ComparisonError("Case selection disagrees with run results")
        if "selected" in selection and (
            type(selection["selected"]) is not int or selection["selected"] != len(ids)
        ):
            raise ComparisonError("Invalid selection count")
    if "operation" in run and run["operation"] not in {"run", "prepare-corpus"}:
        raise ComparisonError("Invalid run operation")
    if run["status"] == "complete":
        required = (
            "operation",
            "code",
            "dataset",
            "corpus",
            "index",
            "pipeline",
            "selection",
            "cases",
        )
        if any(key not in run for key in required):
            raise ComparisonError("Complete run lacks required provenance")
    return run


def source_map(run, field):
    docs = run.get("corpus", {}).get("documents", [])
    if not docs or any(field not in d for d in docs):
        return None
    return {d["document_key"]: d[field] for d in docs}


def eligible_runs(runs, split):
    received, eligible, excluded = [], [], []
    seen = {}
    for run in sorted(runs, key=lambda r: (r["run_id"], digest(r))):
        rid = run["run_id"]
        received.append(
            {
                "run_id": rid,
                "status": run["status"],
                "code": {k: run.get("code", {}).get(k) for k in ("commit", "dirty")},
                "operation_outcome": run.get("operation_error", {}).get("outcome"),
                "selected_case_ids": sorted(c["case_id"] for c in run.get("cases", [])),
                "not_evaluated": [
                    {"case_id": c["case_id"], "outcome": c["outcome"]}
                    for c in sorted(
                        run.get("cases", []), key=lambda row: row["case_id"]
                    )
                    if c["outcome"] != "evaluated"
                ],
            }
        )
        reason = None
        if rid in seen:
            if digest(run) != seen[rid]:
                raise ComparisonError("Conflicting reports for one run identity")
            reason = "duplicate_run_id"
        seen[rid] = digest(run)
        if reason is None:
            if run["status"] != "complete":
                reason = "status_" + run["status"]
            elif run.get("operation") != "run":
                reason = "not_evaluation_operation"
            elif run.get("selection", {}).get("split") != split:
                reason = (
                    "split_membership_unverified"
                    if run.get("selection", {}).get("split") == "all"
                    else "different_split"
                )
        if reason:
            excluded.append({"run_id": rid, "reason": reason})
        else:
            eligible.append(run)
    return eligible, {
        "received": received,
        "eligible": [r["run_id"] for r in eligible],
        "excluded": excluded,
        "effective_repetitions": len(eligible),
    }


def comparability(runs, change_type):
    blockers, contradictions, changed = [], [], []
    sources = [source_map(r, "sha256") for r in runs]
    processed = [source_map(r, "processed_text_sha256") for r in runs]
    different_sources = (
        bool(sources)
        and all(s is not None for s in sources)
        and any(s != sources[0] for s in sources)
    )
    source_known = bool(sources) and all(s is not None for s in sources)
    processed_known = bool(processed) and all(s is not None for s in processed)
    different_processed = processed_known and any(s != processed[0] for s in processed)
    divergent_docs = sorted(
        {
            k
            for s in sources
            if s
            for k in s
            if any(t is not None and t.get(k) != s[k] for t in sources)
        }
    )
    if not source_known:
        blockers.append("source_document_hashes_missing")
    if different_sources:
        blockers.append("source_documents_changed")
    if not processed_known:
        blockers.append("processed_text_hashes_missing")
    if different_processed:
        changed.append("ingestion")
        blockers.append("anchor_revalidation_unverifiable_in_run_1")
    # run/1 stores only anchors_verified (a count), not per-anchor identity,
    # processed-text binding and validation results. No LIMITED attestation exists.
    anchor = {
        "status": "unverified",
        "reason": "run_1_has_no_per_anchor_revalidation_attestation",
        "limited_available": False,
    }
    for group, fields in GROUP_FIELDS.items():
        values = [r.get("pipeline", {}) for r in runs]
        if any(any(f not in v for f in fields) for v in values):
            blockers.append(group + "_configuration_missing")
        elif values and any(
            {f: v[f] for f in fields} != {f: values[0][f] for f in fields}
            for v in values
        ):
            changed.append(group)
    indexes = [r.get("index", {}) for r in runs]
    if any(any(f not in v for f in INDEX_FIELDS) for v in indexes):
        blockers.append("index_configuration_missing")
    elif indexes and any(
        {f: v[f] for f in INDEX_FIELDS} != {f: indexes[0][f] for f in INDEX_FIELDS}
        for v in indexes
    ):
        changed.append("index")
    observed_indexes = [v.get("document_index_digests_observed") for v in indexes]
    if (
        all(v is not None for v in observed_indexes)
        and observed_indexes
        and any(v != observed_indexes[0] for v in observed_indexes)
    ):
        if "index" not in changed:
            changed.append("index")
    if change_type != "end_to_end":
        contradictions = [
            "declared_" + change_type + "_but_changed_" + group
            for group in changed
            if group != change_type
        ]
    # A clean, identical commit is available code identity evidence. Different
    # SHAs are not INVALID, but run/1 has no evaluator digest/version to bridge them.
    commits = [r.get("code", {}).get("commit") for r in runs]
    clean = bool(runs) and all(r.get("code", {}).get("dirty") is False for r in runs)
    same_code = bool(commits) and all(commits) and len(set(commits)) == 1 and clean
    if not clean:
        blockers.append("dirty_or_unverified_code")
    if not same_code:
        blockers.append("evaluator_compatibility_unverified")
    # Conservatively compare unclassified pipeline/index configuration as well.
    pipeline_fields = {f for fields in GROUP_FIELDS.values() for f in fields}
    extras = [
        {k: v for k, v in r.get("pipeline", {}).items() if k not in pipeline_fields}
        for r in runs
    ]
    if extras and any(v != extras[0] for v in extras):
        blockers.append("unclassified_pipeline_configuration_changed")
    for run in runs:
        for row in run.get("cases", []):
            observed = get(row, "response.generation_model_observed")
            configured = run.get("pipeline", {}).get("generation_model_configured")
            if observed is not None and observed != configured:
                blockers.append("observed_generation_model_differs_from_configuration")
    if not changed:
        blockers.append("no_experimental_group_change_demonstrated")
    state = (
        "INVALID"
        if different_sources
        else "UNVERIFIED"
        if blockers or contradictions or not runs
        else "VALID_END_TO_END"
        if len(set(changed)) > 1
        else "VALID_CONTROLLED"
    )
    return {
        "status": state,
        "blocking_conditions": sorted(set(blockers)),
        "changed_groups": sorted(set(changed)),
        "configuration_evidence": [
            {
                "run_id": r["run_id"],
                "code": {k: r.get("code", {}).get(k) for k in ("commit", "dirty")},
                "pipeline_digest": digest(r.get("pipeline", {})),
                "index_configuration_digest": digest(
                    {k: r.get("index", {}).get(k) for k in INDEX_FIELDS}
                ),
                "observed_index_digest": digest(
                    r.get("index", {}).get("document_index_digests_observed")
                )
                if r.get("index", {}).get("document_index_digests_observed") is not None
                else None,
            }
            for r in runs
        ],
        "contradictions": sorted(contradictions),
        "source_identity": {
            "verified_identical": source_known and not different_sources,
            "divergent_documents": divergent_docs,
            "by_run": [
                {"run_id": r["run_id"], "documents": s}
                for r, s in zip(runs, sources, strict=True)
            ],
        },
        "processed_text": {
            "status": "different"
            if different_processed
            else "identical"
            if processed_known
            else "unverified",
            "by_run": [
                {"run_id": r["run_id"], "documents": s}
                for r, s in zip(runs, processed, strict=True)
            ],
        },
        "anchor_revalidation": anchor,
        "evaluator_compatibility": {
            "status": "verified_same_clean_commit" if same_code else "unverified",
            "different_commits": len(set(commits)) > 1,
            "reason": "same_clean_code_and_run_schema"
            if same_code
            else "run_1_has_no_evaluator_identity_to_bridge_commits",
        },
    }


def populations(baseline, candidate):
    sides = []
    per_run = []
    not_evaluated = []
    for label, runs in (("baseline", baseline), ("candidate", candidate)):
        combined = set()
        for r in runs:
            pairs = {(c["case_id"], c["case_digest"]) for c in r["cases"]}
            combined |= pairs
            per_run.append(
                {
                    "side": label,
                    "run_id": r["run_id"],
                    "cases": sorted(c[0] for c in pairs),
                }
            )
            not_evaluated.extend(
                {
                    "side": label,
                    "run_id": r["run_id"],
                    "case_id": c["case_id"],
                    "reason": c["outcome"],
                }
                for c in r["cases"]
                if c["outcome"] != "evaluated"
            )
        sides.append(combined)
    b, c = sides
    all_runs = baseline + candidate
    fixed = bool(all_runs) and all(
        {(c["case_id"], c["case_digest"]) for c in r["cases"]} == b == c
        for r in all_runs
    )
    common = (
        set.intersection(
            *({(c["case_id"], c["case_digest"]) for c in r["cases"]} for r in all_runs)
        )
        if baseline and candidate
        else set()
    )
    by_id = defaultdict(set)
    for cid, cd in b | c:
        by_id[cid].add(cd)
    divergent = sorted(cid for cid, ds in by_id.items() if len(ds) > 1)
    common = {p for p in common if p[0] not in divergent}
    identities = [r.get("dataset", {}) for r in all_runs]
    datasets_identical = (
        bool(identities)
        and all(
            all(k in d for k in ("dataset_id", "dataset_version", "dataset_digest"))
            for d in identities
        )
        and all(d == identities[0] for d in identities)
    )
    return common, {
        "baseline": sorted({p[0] for p in b}),
        "candidate": sorted({p[0] for p in c}),
        "intersection": [
            {"case_id": p[0], "case_digest": p[1]} for p in sorted(common)
        ],
        "baseline_only": sorted({p[0] for p in b} - {p[0] for p in c}),
        "candidate_only": sorted({p[0] for p in c} - {p[0] for p in b}),
        "digest_divergent": divergent,
        "fixed_population": fixed,
        "datasets_identical": datasets_identical,
        "per_run": per_run,
        "not_evaluated": not_evaluated,
    }


def metric_specs(runs):
    specs = dict(METRICS)
    for run in runs:
        for case in run["cases"]:
            grounding = get(case, "evaluation.groundedness") or {}
            for collection, identity, fields in (
                (
                    "required_facts",
                    "fact_id",
                    ("literal_check", "context_evidence_available"),
                ),
                ("forbidden_claims", "claim_id", ("literal_check",)),
                ("canaries", "name", ("literal_check",)),
            ):
                for item in grounding.get(collection, []):
                    # Hash labels as well: a canary name is not necessarily public.
                    key = digest(item.get(identity))
                    for field in fields:
                        name = collection + ":" + key + ":" + field
                        specs[name] = (
                            "groundedness",
                            "#" + collection + ":" + identity + ":" + key + ":" + field,
                            -1 if collection == "canaries" else None,
                        )
    return dict(sorted(specs.items()))


def metric_observation(case, path):
    if path.startswith("#"):
        collection, identity, key, field = path[1:].split(":")
        items = get(case, "evaluation.groundedness." + collection) or []
        matches = [i.get(field) for i in items if digest(i.get(identity)) == key]
        metric = matches[0] if len(matches) == 1 else None
        if not isinstance(metric, dict):
            return {"status": "missing_observation", "value": None}
        return {
            "status": metric["status"],
            "value": metric.get("value") if number(metric.get("value")) else None,
        }
    if not path.startswith("@"):
        metric = get(case.get("evaluation", {}), path)
        if not isinstance(metric, dict):
            return {"status": "missing_observation", "value": None}
        # Numeric and state whitelist: literal matches, notes and prose never pass.
        return {
            "status": metric["status"],
            "value": metric.get("value") if number(metric.get("value")) else None,
            **{k: metric[k] for k in ("numerator", "denominator") if k in metric},
        }
    name = path[1:]
    if name == "latency_seconds":
        value = case.get(name)
    elif name == "infrastructure_failure":
        value = case["outcome"].startswith("infra_")
    else:
        calls = (
            [
                call
                for a in case.get("attempts", [])
                for call in a.get("provider_calls", [])
            ]
            if all(
                isinstance(a.get("provider_calls", []), list)
                for a in case.get("attempts", [])
            )
            else []
        )
        if name == "observed_total_tokens":
            # Missing usage is not zero. Include all attempts as run operation cost.
            value = (
                sum(call["observed"]["total_tokens"] for call in calls)
                if calls
                and all(
                    isinstance(call, dict)
                    and number(get(call, "observed.total_tokens"))
                    for call in calls
                )
                else None
            )
        else:
            value = (
                sum(call["estimated"] for call in calls)
                if calls
                and all(
                    isinstance(call, dict) and number(call.get("estimated"))
                    for call in calls
                )
                else None
            )
    return {
        "status": "computed" if number(value) else "missing_observation",
        "value": value if number(value) else None,
    }


def stats(values):
    return {
        "values": values,
        "mean": mean(values) if values else None,
        "min": min(values) if values else None,
        "max": max(values) if values else None,
        "valid_observations": len(values),
    }


def direction(delta, preference):
    if delta is None:
        return "not_comparable"
    if delta == 0:
        return "unchanged"
    if preference is None:
        return "observed_change"
    return "favorable" if delta * preference > 0 else "unfavorable"


def candidate_record(
    case_id, dimension, metric, b, c, delta, run_ids, technical, reason
):
    return {
        "case_id": case_id,
        "dimension": dimension,
        "metric": metric,
        "baseline": b,
        "candidate": c,
        "delta": delta,
        "evidence": {
            "run_ids": run_ids,
            "basis": "paired_numeric_observations_or_sanitized_incident",
        },
        "reason": reason,
        "compatibility": technical,
        "review_status": "pending",
        "requires_human_review": True,
        "severity": None,
        "reviewer": None,
        "confirmed_regression": False,
    }


def compare_runs(baseline, candidate, *, change_type, split="dev", purpose=None):
    """Return deterministic analysis only. Does not mutate supplied reports."""
    if change_type not in CHANGE_TYPES or split not in {"dev", "holdout"}:
        raise ComparisonError("Invalid change type or split")
    if split == "holdout" and purpose not in {"audit", "release_review", "research"}:
        raise ComparisonError("Holdout requires an explicit comparison purpose")
    if not baseline or not candidate:
        raise ComparisonError("Both comparison sides require inputs")
    for r in baseline + candidate:
        validate_run(r)
    # Cross-side or same-side conflicting identities are report integrity errors.
    identities = {}
    for r in baseline + candidate:
        if r["run_id"] in identities and identities[r["run_id"]] != digest(r):
            raise ComparisonError("Conflicting reports for one run identity")
        identities[r["run_id"]] = digest(r)
    b, br = eligible_runs(baseline, split)
    c, cr = eligible_runs(candidate, split)
    overlap = sorted(set(br["eligible"]) & set(cr["eligible"]))
    if overlap:
        c = [r for r in c if r["run_id"] not in overlap]
        cr["eligible"] = [r["run_id"] for r in c]
        cr["excluded"].extend(
            {"run_id": rid, "reason": "shared_with_baseline_not_independent"}
            for rid in overlap
        )
        cr["effective_repetitions"] = len(c)
    technical = comparability(b + c, change_type)
    common, population = populations(b, c)
    blockers = list(technical["blocking_conditions"])
    if any(r.get("code", {}).get("dirty") is True for r in baseline + candidate):
        blockers.append("received_run_has_dirty_code")
    if technical["contradictions"]:
        blockers.append("experimental_declaration_contradiction")
    generation = change_type in {"prompt", "generation", "end_to_end"} or bool(
        technical["contradictions"]
    )
    required = 3 if generation else 1
    if len(b) < required or len(c) < required:
        blockers.append("insufficient_independent_repetitions")
    for side in (b, c):
        configs = [
            {
                "pipeline": r.get("pipeline"),
                "index": {k: r.get("index", {}).get(k) for k in INDEX_FIELDS},
                "source": source_map(r, "sha256"),
                "processed": source_map(r, "processed_text_sha256"),
            }
            for r in side
        ]
        if configs and any(v != configs[0] for v in configs):
            blockers.append("inconsistent_configuration_within_side")
    if overlap:
        blockers.append("same_run_on_both_sides")
    if not population["fixed_population"]:
        blockers.append("divergent_case_populations")
    if not population["datasets_identical"]:
        blockers.append("dataset_identity_not_equivalent")
    if population["not_evaluated"]:
        blockers.append("cases_not_evaluated")
    if not common:
        blockers.append("no_paired_cases")
    if not b or not c:
        blockers.append("no_eligible_runs_on_one_side")
    runs = b + c
    rows = {r["run_id"]: {row["case_id"]: row for row in r["cases"]} for r in runs}
    metrics, regressions, observed, improvements = [], [], [], []
    for name, (dimension, path, preferred) in metric_specs(runs).items():
        eligibility = metric_interpretation_allowed(
            change_type,
            dimension,
            technical,
            baseline_runs=len(b),
            candidate_runs=len(c),
            required_runs=required,
            blocking_conditions=blockers,
        )
        interpretable = eligibility["allowed"]
        valid, excluded, pairs = [], [], []
        for cid, cd in sorted(common):
            observations = [
                metric_observation(rows[r["run_id"]][cid], path) for r in runs
            ]
            reasons = []
            for r, o in zip(runs, observations, strict=True):
                row = rows[r["run_id"]][cid]
                if row["outcome"] != "evaluated" and name != "infrastructure_failure":
                    reasons.append({"run_id": r["run_id"], "reason": row["outcome"]})
                elif row.get("incidents") and dimension != "operation":
                    reasons.append(
                        {"run_id": r["run_id"], "reason": "contract_incident"}
                    )
                elif o["status"] != "computed" or not number(o["value"]):
                    reasons.append({"run_id": r["run_id"], "reason": o["status"]})
                elif (
                    "denominator" in o
                    and o["denominator"] == 0
                    and name != "selection_loss"
                ):
                    reasons.append(
                        {"run_id": r["run_id"], "reason": "invalid_denominator"}
                    )
            if name == "doc_precision" and (
                any("denominator" not in o for o in observations)
                or len({o.get("denominator") for o in observations}) != 1
            ):
                reasons.append({"reason": "incompatible_doc_precision_denominators"})
            if reasons:
                excluded.append({"case_id": cid, "reasons": reasons})
                continue
            valid.append(cid)
            bv = [o["value"] for o in observations[: len(b)]]
            cv = [o["value"] for o in observations[len(b) :]]
            bs, cs = stats(bv), stats(cv)
            delta = cs["mean"] - bs["mean"]
            direct = direction(delta, preferred if interpretable else None)
            item = {
                "case_id": cid,
                "case_digest": cd,
                "baseline": bs,
                "candidate": cs,
                "delta": delta,
                "direction": direct,
                "interpretation_eligibility": eligibility,
                "observations": [
                    {
                        "side": "baseline" if i < len(b) else "candidate",
                        "run_id": r["run_id"],
                        **o,
                    }
                    for i, (r, o) in enumerate(zip(runs, observations, strict=True))
                ],
            }
            pairs.append(item)
            if delta:
                observed.append(
                    {
                        "case_id": cid,
                        "dimension": dimension,
                        "metric": name,
                        "delta": delta,
                        "direction": direct,
                    }
                )
            if interpretable and direct == "unfavorable":
                regressions.append(
                    candidate_record(
                        cid,
                        dimension,
                        name,
                        bs,
                        cs,
                        delta,
                        [r["run_id"] for r in runs],
                        technical["status"],
                        "observed_unfavorable_signal_not_confirmed_regression",
                    )
                )
            if interpretable and direct == "favorable":
                improvements.append(
                    {
                        "case_id": cid,
                        "dimension": dimension,
                        "metric": name,
                        "delta": delta,
                        "confirmed": False,
                    }
                )
        side_stats = []
        repetitions = []
        for label, side in (("baseline", b), ("candidate", c)):
            values = []
            for r in side:
                observations = [
                    metric_observation(rows[r["run_id"]][cid], path) for cid in valid
                ]
                value = (
                    mean([o["value"] for o in observations]) if observations else None
                )
                repetitions.append(
                    {
                        "side": label,
                        "run_id": r["run_id"],
                        "value": value,
                        "case_count": len(valid),
                        "case_ids": valid,
                    }
                )
                if value is not None:
                    values.append(value)
            side_stats.append(stats(values))
        bs, cs = side_stats
        delta = (
            cs["mean"] - bs["mean"]
            if bs["mean"] is not None and cs["mean"] is not None
            else None
        )
        metrics.append(
            {
                "metric": name,
                "dimension": dimension,
                "population": valid,
                "case_count": len(valid),
                "excluded_cases": excluded,
                "baseline": bs,
                "candidate": cs,
                "repetitions": repetitions,
                "delta": delta,
                "direction": direction(delta, preferred if interpretable else None),
                "interpretation_eligibility": eligibility
                if valid
                else {
                    **eligibility,
                    "allowed": False,
                    "reasons": sorted(
                        set(eligibility["reasons"]) | {"missing_observation"}
                    ),
                },
                "cases": pairs,
                "interpretation": "deterministic_descriptive_only"
                if interpretable
                else "noncausal_observation_only",
                "aggregation": "macro_mean_by_case_per_run_then_mean_by_side_on_fixed_metric_population",
                "range_interpretation": "descriptive_min_max_not_confidence_or_significance",
            }
        )
    incidents = isolation_incidents(baseline, candidate, split)
    # Visibility is independent of eligibility; scope is attached afterwards,
    # using the same final inventories that define metric repetitions.
    inventories = {"baseline": br, "candidate": cr}
    paired_ids = {case_id for case_id, _ in common}
    for incident in incidents:
        inventory = inventories[incident["side"]]
        included_run = incident["run_id"] in inventory["eligible"]
        reasons = {
            row["reason"]
            for row in inventory["excluded"]
            if row["run_id"] == incident["run_id"] and not included_run
        }
        if incident["declared_split"] != split:
            reasons.add(
                "split_membership_unverified"
                if incident["declared_split"] in {"all", None}
                else "different_split"
            )
        if included_run and incident["case_id"] not in paired_ids:
            reasons.add("case_not_in_paired_population")
        incident["in_selected_population"] = (
            included_run and incident["case_id"] in paired_ids
        )
        incident["exclusion_reasons"] = sorted(reasons)
    baseline_incidents = {
        (i["case_id"], i["code"])
        for i in incidents
        if i["side"] == "baseline" and i["in_selected_population"]
    }
    baseline_all_incidents = {
        (i["case_id"], i["code"]) for i in incidents if i["side"] == "baseline"
    }
    for incident in incidents:
        incident["new_on_candidate"] = incident["side"] == "candidate" and (
            incident["case_id"],
            incident["code"],
        ) not in (
            baseline_incidents
            if incident["in_selected_population"]
            else baseline_all_incidents
        )
        if incident["new_on_candidate"] and incident["in_selected_population"]:
            regressions.append(
                candidate_record(
                    incident["case_id"],
                    "isolation",
                    incident["code"],
                    None,
                    incident,
                    None,
                    [incident["run_id"]],
                    technical["status"],
                    "new_isolation_incident_requires_human_review",
                )
            )
    if incidents:
        blockers.append("isolation_incidents_require_review")
    limitations = [
        "Descriptive observations are not confirmed quality, causality, equivalence or statistical significance.",
        "No global score, thresholds, compensation or automatic severity assignment.",
        "Small samples and independent runs are not proof of statistical confidence; retries are operation costs only.",
        "Distinct run IDs are the recorded unit of independence, not authentication of autonomous execution.",
        "Semantic adjudication and independent ground-truth review remain pending; metrics are not calibrated.",
        "run/1 lacks per-anchor revalidation attestations and evaluator identity across different commits.",
        "run/1 selection=all has no per-case split membership; such runs are excluded rather than guessed.",
        "Per-metric populations exclude missing/N/A/invalid observations across every eligible repetition.",
        "Source/processed hashes are recorded report provenance, not independent authentication of reports.",
    ]
    if split == "holdout":
        limitations.append(
            "Five holdout cases share mandatory evidence with dev; holdout is not fully independent and must not be used automatically for tuning."
        )
    analysis = {
        "declared_change_type": change_type,
        "split": split,
        "purpose": purpose if split == "holdout" else None,
        "runs": {"baseline": br, "candidate": cr, "shared_run_ids": overlap},
        "repetitions": {
            "required_per_side": required,
            "baseline": len(b),
            "candidate": len(c),
            "retries_counted": False,
        },
        "comparability": technical,
        "populations": population,
        "metrics": metrics,
        "observed_changes": observed,
        "improvements": improvements,
        "regression_candidates": regressions,
        "isolation_incidents": incidents,
        "requires_human_review": bool(regressions or incidents),
        "conclusion": {
            "status": "inconclusive" if blockers else "descriptive_only",
            "blocking_conditions": sorted(set(blockers)),
            "confidence": "descriptive_only_no_statistical_claim",
            "confirmed_regressions": [],
            "quality_approval": None,
        },
        "limitations": limitations,
    }
    return {
        "report_schema": COMPARISON_SCHEMA,
        "analysis_digest": digest(analysis),
        "analysis": analysis,
    }


def isolation_incidents(baseline, candidate, split):
    """Inventory all received runs; metric scope is attached by compare_runs."""
    result = []
    seen = set()
    for side, runs in (("baseline", baseline), ("candidate", candidate)):
        for r in sorted(runs, key=lambda r: r["run_id"]):
            cases = sorted(r.get("cases", []), key=lambda c: c["case_id"])
            error = r.get("operation_error", {})
            if error.get("outcome") == "isolation_violated":
                cases = [
                    {
                        "case_id": None,
                        "outcome": "isolation_violated",
                        "incidents": [error["incident"]]
                        if error.get("incident")
                        else [],
                    }
                ] + cases
            for case in cases:
                records = [case] + case.get("attempts", [])
                for record in records:
                    for incident in record.get("incidents") or []:
                        if not isinstance(incident, dict):
                            continue
                        code = incident.get("type")
                        if (
                            record.get("outcome") != "isolation_violated"
                            and code not in INCIDENT_CODES
                        ):
                            continue
                        if code not in INCIDENT_CODES:
                            code = "unrecognized_incident_" + digest(code)[:16]
                        item = {
                            "side": side,
                            "run_id": r["run_id"],
                            "case_id": case["case_id"],
                            "code": code,
                            "evidence": "contract_check_failed_no_foreign_content_copied",
                            "requires_human_review": True,
                            "run_status": r["status"],
                            "declared_split": r.get("selection", {}).get("split"),
                        }
                        identity = digest(item)
                        if identity not in seen:
                            seen.add(identity)
                            result.append(item)
                    if record.get("outcome") == "isolation_violated" and not record.get(
                        "incidents"
                    ):
                        item = {
                            "side": side,
                            "run_id": r["run_id"],
                            "case_id": case["case_id"],
                            "code": "isolation_violated",
                            "evidence": "run_outcome",
                            "requires_human_review": True,
                            "run_status": r["status"],
                            "declared_split": r.get("selection", {}).get("split"),
                        }
                        identity = digest(item)
                        if identity not in seen:
                            seen.add(identity)
                            result.append(item)
    return sorted(
        result, key=lambda i: (i["side"], i["run_id"], i["case_id"] or "", i["code"])
    )
