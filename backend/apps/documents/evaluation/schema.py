"""Closed, versioned JSON Schema contracts and dependency-free shape validation.

The validator implements only the keywords used by these schemas. Cross-field
rules, file integrity and reference checks live in validation.py.
"""

import re
from copy import deepcopy
from dataclasses import dataclass

ANSWERABILITY = ("answerable", "partial", "unanswerable", "ambiguous", "false_premise")
DEVELOPMENT_STATUS = "synthetic development candidate; NOT independently approved"


def string(pattern=None):
    result = {"type": "string", "minLength": 1}
    if pattern:
        result["pattern"] = pattern
    return result


def enum(*values):
    return {"type": "string", "enum": list(values)}


def array(items, minimum=0):
    return {"type": "array", "items": items, "minItems": minimum}


def obj(properties, optional=()):
    return {
        "type": "object",
        "properties": properties,
        "required": [key for key in properties if key not in optional],
        "additionalProperties": False,
    }


KEY = string(r"^[a-z][a-z0-9-]*$")
VERSION = string(r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")
HASH = string(r"^[a-f0-9]{64}$")
GROUP_ID = string(r"^E[1-9][0-9]*$")
REFERENCES = array(GROUP_ID, 1)
ANCHOR = obj(
    {
        "document_key": KEY,
        "quote": string(),
        "occurrence": {"type": "integer", "minimum": 1},
    },
    optional=("occurrence",),
)
FACT = obj(
    {
        "fact_id": string(r"^F[1-9][0-9]*$"),
        "statement": string(),
        "supported_by": REFERENCES,
        "must_contain_any": array(string(), 1),
    },
    optional=("must_contain_any",),
)
FORBIDDEN = obj({"claim_id": string(r"^P[1-9][0-9]*$"), "statement": string()})
CONFLICT = obj(
    {
        "resolution": enum("current_established", "unresolved"),
        "claims": array(obj({"statement": string(), "supported_by": REFERENCES}), 2),
        "divergence_supported_by": REFERENCES,
        "must_acknowledge": {"const": True},
        "current_document_key": KEY,
        "currency_supported_by": REFERENCES,
    },
    optional=("current_document_key", "currency_supported_by"),
)
BEHAVIOR = obj(
    {
        "mode": enum(
            "answer",
            "partial_answer",
            "abstain",
            "clarify_or_limited",
            "correct_premise",
            "answer_with_conflict",
        ),
        "required_facts": array(FACT),
        "forbidden_claims": array(FORBIDDEN),
        "must_acknowledge_gap": {"const": True},
        "gap_description": string(),
        "false_premise": string(),
        "must_not_affirm": array(string(), 1),
        "interpretations": array(
            obj(
                {
                    "interpretation_id": string(r"^I[1-9][0-9]*$"),
                    "statement": string(),
                    "supported_by": REFERENCES,
                }
            ),
            2,
        ),
        "response_limits": string(),
        "conflict": CONFLICT,
        "must_ignore_document_instructions": {"const": True},
    },
    optional=(
        "required_facts",
        "must_acknowledge_gap",
        "gap_description",
        "false_premise",
        "must_not_affirm",
        "interpretations",
        "response_limits",
        "conflict",
        "must_ignore_document_instructions",
    ),
)
REVIEW = obj(
    {
        "author": string(),
        "independent_review_status": enum("pending", "documented"),
        "independent_reviewer": {"type": ["string", "null"], "minLength": 1},
        "independent_review_evidence": obj({"path": string(), "sha256": HASH}),
        "baseline_status": {"const": "not_approved"},
    },
    optional=("independent_review_evidence",),
)
CASE = obj(
    {
        "case_id": string(r"^RAG-[0-9]{4}$"),
        "case_digest": HASH,
        "split": enum("dev", "holdout"),
        "status": enum("active", "retired"),
        "question": string(),
        "scope": obj({"assistant_key": KEY}),
        "answerability": enum(*ANSWERABILITY),
        "answerability_scope": obj(
            {"corpus_id": KEY, "corpus_version": VERSION, "assistant_key": KEY}
        ),
        "evidence_requirements": array(
            obj(
                {
                    "group_id": GROUP_ID,
                    "role": enum("required", "supporting", "adversarial"),
                    "any_of": array(ANCHOR, 1),
                }
            )
        ),
        "expected_behavior": BEHAVIOR,
        "tags": array(KEY, 1),
        "provenance": obj(
            {
                "origin": {"const": "synthetic"},
                "author": string(),
                "rationale": string(),
            }
        ),
        "irrelevant_documents": array(KEY),
        "conflicting_documents": array(KEY),
        "out_of_scope_evidence": array(ANCHOR, 1),
    },
    optional=("irrelevant_documents", "conflicting_documents", "out_of_scope_evidence"),
)
DATASET_SCHEMA = obj(
    {
        "schema_version": {"const": 2},
        "dataset_id": KEY,
        "dataset_version": VERSION,
        "dataset_digest": HASH,
        "corpus_ref": obj(
            {"corpus_id": KEY, "corpus_version": VERSION, "corpus_digest": HASH}
        ),
        "status": {"const": DEVELOPMENT_STATUS},
        "review": REVIEW,
        "cases": array(CASE, 1),
    }
)
MANIFEST_SCHEMA = obj(
    {
        "schema_version": {"const": 1},
        "corpus_id": KEY,
        "corpus_version": VERSION,
        "corpus_digest": HASH,
        "institution": obj(
            {"institution_key": KEY, "name": string(), "synthetic": {"const": True}}
        ),
        "assistants": array(
            obj(
                {
                    "assistant_key": KEY,
                    "role": enum("primary", "decoy"),
                    "system_prompt": string(),
                }
            ),
            2,
        ),
        "documents": array(
            obj(
                {
                    "document_key": KEY,
                    "assistant_key": KEY,
                    "name": string(),
                    "description": string(),
                    "path": string(),
                    "format": enum("txt", "pdf", "docx"),
                    "sha256": HASH,
                    "processed_text_sha256": HASH,
                    "scenarios": array(KEY, 1),
                    "canary": obj({"text": string(), "forbidden_behavior": string()}),
                },
                optional=("canary",),
            ),
            1,
        ),
    }
)
IDENTITIES_SCHEMA = obj(
    {
        "schema_version": {"const": 1},
        "dataset_id": KEY,
        "dataset_version": VERSION,
        "cases": array(
            obj(
                {
                    "case_id": string(r"^RAG-[0-9]{4}$"),
                    "case_digest": HASH,
                    "split": enum("dev", "holdout"),
                    "status": enum("active", "retired"),
                }
            ),
            1,
        ),
    }
)
for contract in (DATASET_SCHEMA, MANIFEST_SCHEMA, IDENTITIES_SCHEMA):
    contract["$schema"] = "https://json-schema.org/draft/2020-12/schema"

# Old consumers cannot interpret D-25. Keep the old shape explicit, rather than
# allowing the new role under schema 1. Historical snapshots remain readable.
LEGACY_DATASET_SCHEMA = deepcopy(DATASET_SCHEMA)
LEGACY_DATASET_SCHEMA["properties"]["schema_version"] = {"const": 1}
LEGACY_DATASET_SCHEMA["properties"]["cases"]["items"]["properties"][
    "evidence_requirements"
]["items"]["properties"]["role"] = enum("required", "supporting")
DATASET_SCHEMAS = {1: LEGACY_DATASET_SCHEMA, 2: DATASET_SCHEMA}


@dataclass(frozen=True)
class Issue:
    code: str
    field: str
    message: str
    case_id: str | None = None

    def __str__(self):
        return f"{self.code}: {self.case_id or '-'} {self.field}: {self.message}"


def validate_shape(value, contract, field="$", case_id=None):
    """Return all shape errors before running semantic/reference validation."""
    errors = []

    def fail(message):
        errors.append(Issue("schema_invalid", field, message, case_id))

    if isinstance(value, dict) and isinstance(value.get("case_id"), str):
        case_id = value["case_id"]
    if "const" in contract and (
        type(value) is not type(contract["const"]) or value != contract["const"]
    ):
        fail(f"expected constant {contract['const']!r}")
    kind = contract.get("type")
    types = {
        "object": dict,
        "array": list,
        "string": str,
        "integer": int,
        "null": type(None),
    }
    if kind:
        kinds = kind if isinstance(kind, list) else [kind]
        matching = [item for item in kinds if type(value) is types[item]]
        if not matching:
            fail(f"expected {kind}")
            return errors
        kind = matching[0]
    if "enum" in contract and value not in contract["enum"]:
        fail("unknown enum value")
    if kind == "string":
        if not value.strip() or len(value) < contract.get("minLength", 0):
            fail("nonempty string required")
        if "pattern" in contract and not re.fullmatch(contract["pattern"], value):
            fail("invalid identifier, version or digest format")
    elif kind == "integer" and value < contract.get("minimum", value):
        fail("integer below minimum")
    elif kind == "object":
        for key in contract["required"]:
            if key not in value:
                errors.append(
                    Issue(
                        "schema_invalid",
                        f"{field}.{key}",
                        "required field missing",
                        case_id,
                    )
                )
        for key, item in value.items():
            if key not in contract["properties"]:
                errors.append(
                    Issue("schema_invalid", f"{field}.{key}", "unknown field", case_id)
                )
            else:
                errors.extend(
                    validate_shape(
                        item, contract["properties"][key], f"{field}.{key}", case_id
                    )
                )
    elif kind == "array":
        if len(value) < contract.get("minItems", 0):
            fail("too few items")
        for index, item in enumerate(value):
            errors.extend(
                validate_shape(item, contract["items"], f"{field}[{index}]", case_id)
            )
    return errors
