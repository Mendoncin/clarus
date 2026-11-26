"""Private E-F02 JSON protocol; no run/comparison schema or scoring imports."""

import json
import math

INPUT_LIMIT = 4 * 1024 * 1024
OUTPUT_LIMIT = 4 * 1024 * 1024
REQUEST_KEYS = {
    "artifacts",
    "case_id",
    "ranking_rows",
    "context_rows",
    "source_rows",
    "response",
    "insufficiency_answer",
    "comparable",
}
ARTIFACT_KEYS = {
    "root",
    "manifest",
    "dataset",
    "identities",
    "corpus_ref",
    "dataset_ref",
}
METRICS = {
    "hit_at_5",
    "required_coverage_at_ctx",
    "full_coverage_at_ctx",
    "mrr_at_20",
    "selection_loss",
}


class ProtocolError(ValueError):
    """Fixed messages only; never include wire data or exception strings."""


def exact_keys(value, required, optional=()):
    if (
        not isinstance(value, dict)
        or not set(required) <= value.keys()
        or value.keys() - set(required) - set(optional)
    ):
        raise ProtocolError("invalid_structure")


def encode(value):
    try:
        return json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError, UnicodeError, RecursionError):
        raise ProtocolError("invalid_json_value") from None


def decode(data):
    def pairs(items):
        answer = {}
        for key, value in items:
            if key in answer:
                raise ProtocolError("duplicate_key")
            answer[key] = value
        return answer

    def constant(value):
        raise ProtocolError("nonfinite_number")

    try:
        result = json.loads(data, object_pairs_hook=pairs, parse_constant=constant)
        # Also rejects lone surrogates and overflowed floats such as 1e999.
        encode(result)
        return result
    except (ValueError, TypeError, UnicodeError, RecursionError):
        raise ProtocolError("invalid_json") from None


def validate_request(payload):
    exact_keys(payload, REQUEST_KEYS, {"identity_context"})
    if "identity_context" in payload:
        exact_keys(
            payload["identity_context"], {"commit", "location", "components", "issues"}
        )
        context = payload["identity_context"]
        if (
            not isinstance(context["commit"], str)
            or not isinstance(context["location"], str)
            or not isinstance(context["components"], list)
            or not isinstance(context["issues"], list)
            or any(not isinstance(i, str) or not i for i in context["issues"])
        ):
            raise ProtocolError("invalid_identity_context")
        for component in context["components"]:
            exact_keys(
                component, {"path", "sha256", "raw_sha256", "git_sha256", "checkout"}
            )
            if any(
                not isinstance(component[k], str)
                for k in ("path", "sha256", "raw_sha256", "checkout")
            ) or (
                component["git_sha256"] is not None
                and not isinstance(component["git_sha256"], str)
            ):
                raise ProtocolError("invalid_identity_context")
    artifacts = payload["artifacts"]
    exact_keys(artifacts, ARTIFACT_KEYS)
    for name in ("root", "manifest", "dataset", "identities"):
        if not isinstance(artifacts[name], str) or not artifacts[name]:
            raise ProtocolError("invalid_artifact_path")
    for key, fields in (
        ("corpus_ref", {"corpus_id", "corpus_version", "corpus_digest"}),
        ("dataset_ref", {"dataset_id", "dataset_version", "dataset_digest"}),
    ):
        exact_keys(artifacts[key], fields)
        if any(not isinstance(v, str) or not v for v in artifacts[key].values()):
            raise ProtocolError("invalid_artifact_identity")
    if not isinstance(payload["case_id"], str) or not payload["case_id"]:
        raise ProtocolError("invalid_case_id")
    if type(payload["comparable"]) is not bool:
        raise ProtocolError("missing_comparability")
    if payload["insufficiency_answer"] is not None and (
        not isinstance(payload["insufficiency_answer"], str)
        or not payload["insufficiency_answer"].strip()
    ):
        raise ProtocolError("invalid_insufficiency_answer")
    for name in ("ranking_rows", "context_rows", "source_rows"):
        rows = payload[name]
        if rows is not None and (
            not isinstance(rows, list) or any(not isinstance(r, dict) for r in rows)
        ):
            raise ProtocolError("invalid_observation_rows")
    if payload["response"] is not None:
        exact_keys(
            payload["response"],
            {"status", "text"},
            {"generation_performed", "error_code"},
        )


def validate_evaluation(value):
    """Check completeness of the existing evaluation envelope, without computing it.

    Detailed metric semantics stay in the approved B evaluators and golden oracle.
    This is private transport validation, not a new public evaluation schema.
    """
    exact_keys(value, {"retrieval", "sources", "groundedness", "answerability"})
    required = {
        "retrieval": {
            "case_id",
            "metrics",
            "groups",
            "ranking_observed",
            "context_observed",
            "adversarial_groups",
            "supporting_groups",
        },
        "groundedness": {
            "case_id",
            "expected_mode",
            "generation_status",
            "required_facts",
            "forbidden_claims",
            "canaries",
            "adversarial_context",
            "adversarial_context_spans",
            "semantic_groundedness",
            "requires_human_review",
            "limitations",
        },
        "answerability": {
            "case_id",
            "answerability",
            "expected_mode",
            "system_abstention_status",
            "system_abstention_contract",
            "canonical_insufficiency_literal",
            "empty_response",
            "technical_error",
            "abstention_origin",
            "semantic_behavior",
            "undue_response",
            "undue_refusal",
            "expected_gap_declared",
            "gap_acknowledged",
            "required_literal_checks",
            "forbidden_literal_checks",
            "canary_literal_checks",
            "adversarial_context",
            "adversarial_context_spans",
            "requires_human_review",
        },
    }
    for family, fields in required.items():
        exact_keys(
            value[family],
            fields,
            {"cross_observation_selection_loss"} if family == "retrieval" else (),
        )
    exact_keys(value["retrieval"]["metrics"], METRICS)
    if any(
        not isinstance(metric, dict)
        for metric in value["retrieval"]["metrics"].values()
    ):
        raise ProtocolError("invalid_metric_type")
    source_common = {
        "source_meaning",
        "document_basis",
        "traceability",
        "source_context_correspondence",
        "duplicate_sources",
        "source_chunk_id_correspondence",
        "doc_precision",
        "documents",
    }
    source_observed = {
        "precision_on_judged_documents",
        "judgment_coverage",
        "counts",
        "expected_present",
        "expected_absent",
        "irrelevant_present",
        "conflicting_present",
        "adversarial_present",
        "unjudged_present",
    }
    exact_keys(value["sources"], source_common, source_observed)
    extra = value["sources"].keys() & source_observed
    if extra and extra != source_observed:
        raise ProtocolError("partial_sources")

    def walk(item):
        if isinstance(item, dict):
            if "status" in item or "value" in item:
                if (
                    not {"value", "status", "reason"} <= item.keys()
                    or item["status"]
                    not in {
                        "computed",
                        "not_applicable",
                        "inconclusive",
                        "human_review_pending",
                        "invalid_input",
                    }
                    or (item["status"] != "computed" and item["value"] is not None)
                ):
                    raise ProtocolError("invalid_metric_result")
            for child in item.values():
                walk(child)
        elif isinstance(item, list):
            for child in item:
                walk(child)
        elif isinstance(item, float) and not math.isfinite(item):
            raise ProtocolError("nonfinite_number")

    walk(value)
    encode(value)


def validate_reply(reply, child_pid):
    exact_keys(reply, {"ok", "runtime"}, {"evaluation", "error", "identity"})
    runtime = reply["runtime"]
    exact_keys(
        runtime,
        {
            "pid",
            "prepared_pid",
            "phase",
            "modules",
            "import_events",
            "forbidden_modules",
            "blocked_operations",
            "isolated",
            "bytecode_writes_disabled",
            "environment_keys",
        },
    )
    if type(runtime["pid"]) is not int or runtime["pid"] != child_pid:
        raise ProtocolError("wrong_child_pid")
    if type(reply["ok"]) is not bool:
        raise ProtocolError("invalid_success_type")
    if reply["ok"]:
        if (
            set(reply) != {"ok", "runtime", "evaluation", "identity"}
            or runtime["prepared_pid"] != child_pid
            or runtime["phase"] != "complete"
            or runtime["isolated"] != 1
            or runtime["bytecode_writes_disabled"] is not True
            or runtime["forbidden_modules"] != []
            or runtime["blocked_operations"] != []
        ):
            raise ProtocolError("incomplete_or_nonisolated_result")
        if not isinstance(runtime["modules"], list) or not runtime["modules"]:
            raise ProtocolError("missing_module_inventory")
        for module in runtime["modules"]:
            exact_keys(module, {"name", "origin", "loaded"})
            if (
                not isinstance(module["name"], str)
                or not isinstance(module["origin"], str)
                or type(module["loaded"]) is not bool
            ):
                raise ProtocolError("invalid_module_inventory")
        validate_evaluation(reply["evaluation"])
        from .scorer_identity import validate_identity

        try:
            validate_identity(reply["identity"])
        except (ValueError, KeyError, TypeError):
            raise ProtocolError("invalid_identity") from None
    else:
        if set(reply) != {"ok", "runtime", "error"}:
            raise ProtocolError("partial_failure_result")
        exact_keys(reply["error"], {"kind", "phase", "code"})
        if any(not isinstance(v, str) or not v for v in reply["error"].values()):
            raise ProtocolError("invalid_failure")
