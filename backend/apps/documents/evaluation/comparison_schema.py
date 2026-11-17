"""Closed JSON Schema for clarus.ai-evaluation.comparison/1, dependency-free.

SCHEMA is a standard draft-2020-12 schema, exportable with json.dumps(SCHEMA).
validate implements precisely the keywords used here; no remote refs or I/O.
"""

import math
import re

from .comparison import CHANGE_TYPES, COMPARISON_SCHEMA, STATES, ComparisonError


def obj(properties, optional=()):
    return {
        "type": "object",
        "properties": properties,
        "required": [k for k in properties if k not in optional],
        "additionalProperties": False,
    }


def array(items):
    return {"type": "array", "items": items}


def nullable(contract):
    return {"anyOf": [contract, {"type": "null"}]}


TEXT = {"type": "string"}
BOOL = {"type": "boolean"}
NULL = {"type": "null"}
COUNT = {"type": "integer", "minimum": 0}
NUMBER = {"type": "number"}
VALUE = {"anyOf": [NUMBER, BOOL, NULL]}
IDENTITY = {"type": "string", "pattern": r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$"}
HASH = {"type": "string", "pattern": r"^[a-f0-9]{64}$"}
IDS = array(IDENTITY)
STRINGS = array(TEXT)
STATS = obj(
    {
        "values": array({"anyOf": [NUMBER, BOOL]}),
        "mean": nullable(NUMBER),
        "min": VALUE,
        "max": VALUE,
        "valid_observations": COUNT,
    }
)
SIDE = {"enum": ["baseline", "candidate"]}
DIRECTION = {
    "enum": [
        "favorable",
        "unfavorable",
        "unchanged",
        "not_comparable",
        "observed_change",
    ]
}
INCIDENT = obj(
    {
        "side": SIDE,
        "run_id": IDENTITY,
        "case_id": nullable(IDENTITY),
        "code": TEXT,
        "evidence": TEXT,
        "requires_human_review": {"const": True},
        "run_status": TEXT,
        "new_on_candidate": BOOL,
        "declared_split": {"enum": [None, "dev", "holdout", "all"]},
        "in_selected_population": BOOL,
        "exclusion_reasons": STRINGS,
    },
    optional=("declared_split", "in_selected_population", "exclusion_reasons"),
)
CANDIDATE = obj(
    {
        "case_id": nullable(IDENTITY),
        "dimension": TEXT,
        "metric": TEXT,
        "baseline": nullable(STATS),
        "candidate": {"anyOf": [STATS, INCIDENT]},
        "delta": nullable(NUMBER),
        "evidence": obj({"run_ids": IDS, "basis": TEXT}),
        "reason": TEXT,
        "compatibility": {"enum": list(STATES)},
        "review_status": {"const": "pending"},
        "requires_human_review": {"const": True},
        "severity": NULL,
        "reviewer": NULL,
        "confirmed_regression": {"const": False},
    }
)
OBSERVATION = obj(
    {
        "side": SIDE,
        "run_id": IDENTITY,
        "status": TEXT,
        "value": VALUE,
        "numerator": NUMBER,
        "denominator": NUMBER,
    },
    optional=("numerator", "denominator"),
)
ELIGIBILITY = obj(
    {
        "allowed": BOOL,
        "reasons": STRINGS,
        "required_baseline_runs": {"enum": [1, 3]},
        "required_candidate_runs": {"enum": [1, 3]},
        "actual_baseline_runs": COUNT,
        "actual_candidate_runs": COUNT,
    }
)
PAIR = obj(
    {
        "case_id": IDENTITY,
        "case_digest": HASH,
        "baseline": STATS,
        "candidate": STATS,
        "delta": NUMBER,
        "direction": DIRECTION,
        "interpretation_eligibility": ELIGIBILITY,
        "observations": array(OBSERVATION),
    },
    optional=("interpretation_eligibility",),
)
METRIC = obj(
    {
        "metric": TEXT,
        "dimension": TEXT,
        "population": IDS,
        "case_count": COUNT,
        "excluded_cases": array(
            obj(
                {
                    "case_id": IDENTITY,
                    "reasons": array(
                        obj({"run_id": IDENTITY, "reason": TEXT}, optional=("run_id",))
                    ),
                }
            )
        ),
        "baseline": STATS,
        "candidate": STATS,
        "repetitions": array(
            obj(
                {
                    "side": SIDE,
                    "run_id": IDENTITY,
                    "value": nullable(NUMBER),
                    "case_count": COUNT,
                    "case_ids": IDS,
                }
            )
        ),
        "delta": nullable(NUMBER),
        "direction": DIRECTION,
        "interpretation_eligibility": ELIGIBILITY,
        "cases": array(PAIR),
        "interpretation": TEXT,
        "aggregation": {
            "const": "macro_mean_by_case_per_run_then_mean_by_side_on_fixed_metric_population"
        },
        "range_interpretation": {
            "const": "descriptive_min_max_not_confidence_or_significance"
        },
    },
    optional=("interpretation_eligibility",),
)
RUNS = obj(
    {
        "received": array(
            obj(
                {
                    "run_id": IDENTITY,
                    "status": TEXT,
                    "code": obj({"commit": nullable(TEXT), "dirty": nullable(BOOL)}),
                    "operation_outcome": nullable(TEXT),
                    "selected_case_ids": IDS,
                    "not_evaluated": array(obj({"case_id": IDENTITY, "outcome": TEXT})),
                },
                optional=("operation_outcome",),
            )
        ),
        "eligible": IDS,
        "excluded": array(obj({"run_id": IDENTITY, "reason": TEXT})),
        "effective_repetitions": COUNT,
    }
)
DOCUMENTS = nullable({"type": "object", "additionalProperties": HASH})
BY_RUN = array(obj({"run_id": IDENTITY, "documents": DOCUMENTS}))
TECHNICAL = obj(
    {
        "status": {"enum": list(STATES)},
        "blocking_conditions": STRINGS,
        "changed_groups": array({"enum": list(CHANGE_TYPES)}),
        "configuration_evidence": array(
            obj(
                {
                    "run_id": IDENTITY,
                    "code": obj({"commit": nullable(TEXT), "dirty": nullable(BOOL)}),
                    "pipeline_digest": HASH,
                    "index_configuration_digest": HASH,
                    "observed_index_digest": nullable(HASH),
                }
            )
        ),
        "contradictions": STRINGS,
        "source_identity": obj(
            {"verified_identical": BOOL, "divergent_documents": IDS, "by_run": BY_RUN}
        ),
        "processed_text": obj(
            {
                "status": {"enum": ["different", "identical", "unverified"]},
                "by_run": BY_RUN,
            }
        ),
        "anchor_revalidation": obj(
            {
                "status": {"const": "unverified"},
                "reason": TEXT,
                "limited_available": {"const": False},
            }
        ),
        "evaluator_compatibility": obj(
            {
                "status": {"enum": ["verified_same_clean_commit", "unverified"]},
                "different_commits": BOOL,
                "reason": TEXT,
            }
        ),
    }
)
POPULATIONS = obj(
    {
        "baseline": IDS,
        "candidate": IDS,
        "intersection": array(obj({"case_id": IDENTITY, "case_digest": HASH})),
        "baseline_only": IDS,
        "candidate_only": IDS,
        "digest_divergent": IDS,
        "fixed_population": BOOL,
        "datasets_identical": BOOL,
        "per_run": array(obj({"side": SIDE, "run_id": IDENTITY, "cases": IDS})),
        "not_evaluated": array(
            obj({"side": SIDE, "run_id": IDENTITY, "case_id": IDENTITY, "reason": TEXT})
        ),
    }
)
ANALYSIS = obj(
    {
        "declared_change_type": {"enum": list(CHANGE_TYPES)},
        "split": {"enum": ["dev", "holdout"]},
        "purpose": {"enum": [None, "audit", "release_review", "research"]},
        "runs": obj({"baseline": RUNS, "candidate": RUNS, "shared_run_ids": IDS}),
        "repetitions": obj(
            {
                "required_per_side": {"enum": [1, 3]},
                "baseline": COUNT,
                "candidate": COUNT,
                "retries_counted": {"const": False},
            }
        ),
        "comparability": TECHNICAL,
        "populations": POPULATIONS,
        "metrics": array(METRIC),
        "observed_changes": array(
            obj(
                {
                    "case_id": IDENTITY,
                    "dimension": TEXT,
                    "metric": TEXT,
                    "delta": NUMBER,
                    "direction": DIRECTION,
                }
            )
        ),
        "improvements": array(
            obj(
                {
                    "case_id": IDENTITY,
                    "dimension": TEXT,
                    "metric": TEXT,
                    "delta": NUMBER,
                    "confirmed": {"const": False},
                }
            )
        ),
        "regression_candidates": array(CANDIDATE),
        "isolation_incidents": array(INCIDENT),
        "requires_human_review": BOOL,
        "conclusion": obj(
            {
                "status": {"enum": ["inconclusive", "descriptive_only"]},
                "blocking_conditions": STRINGS,
                "confidence": {"const": "descriptive_only_no_statistical_claim"},
                "confirmed_regressions": {"const": []},
                "quality_approval": NULL,
            }
        ),
        "limitations": STRINGS,
    }
)
SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": COMPARISON_SCHEMA,
    **obj(
        {
            "report_schema": {"const": COMPARISON_SCHEMA},
            "analysis_digest": HASH,
            "analysis": ANALYSIS,
            "comparison_id": HASH,
            "created_at": {
                "type": "string",
                "pattern": r"^\d{4}-\d{2}-\d{2}T.*\+00:00$",
            },
        }
    ),
}


def validate(value, contract=SCHEMA):
    """Reject invalid shapes without interpolating potentially private values."""
    if "anyOf" in contract:
        for alternative in contract["anyOf"]:
            try:
                validate(value, alternative)
                return
            except ComparisonError:
                pass
        raise ComparisonError("Comparison schema alternatives failed")
    if "const" in contract and (
        type(value) is not type(contract["const"]) or value != contract["const"]
    ):
        raise ComparisonError("Comparison constant violated")
    if "enum" in contract and not any(
        type(value) is type(v) and value == v for v in contract["enum"]
    ):
        raise ComparisonError("Comparison enum violated")
    kind = contract.get("type")
    types = {
        "object": (dict,),
        "array": (list,),
        "string": (str,),
        "integer": (int,),
        "number": (int, float),
        "boolean": (bool,),
        "null": (type(None),),
    }
    if kind and type(value) not in types[kind]:
        raise ComparisonError("Comparison schema type violated")
    if type(value) in (int, float) and (
        not math.isfinite(value) or value < contract.get("minimum", value)
    ):
        raise ComparisonError("Comparison number violated")
    if (
        kind == "string"
        and "pattern" in contract
        and re.fullmatch(contract["pattern"], value) is None
    ):
        raise ComparisonError("Comparison identifier violated")
    if kind == "object":
        if not set(contract.get("required", [])) <= value.keys():
            raise ComparisonError("Comparison field missing")
        for key, item in value.items():
            child = contract.get("properties", {}).get(
                key, contract.get("additionalProperties", True)
            )
            if child is False:
                raise ComparisonError("Unknown comparison field")
            if isinstance(child, dict):
                validate(item, child)
    if kind == "array":
        for item in value:
            validate(item, contract["items"])
