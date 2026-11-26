"""Pure observation boundary for BK-020 B; no production adapters or run format.

prepare_case consumes an explicitly selected, Phase-A-validated case. The caller
retains responsibility for full dataset/identity/source-byte validation, including
the global cross-case adversarial catalog. Additional global resolved spans may
be supplied here; current-case and manifest canaries are always checked again.
"""

from collections.abc import Mapping
from dataclasses import asdict, dataclass
from types import MappingProxyType

from .digests import case_digest, corpus_digest, sha256
from .schema import CASE, MANIFEST_SCHEMA, Issue, validate_shape
from .spans import SpanError, covered_length, resolve_anchor


class EvaluationInputError(ValueError):
    """Structural failures never become metric zeros or enter denominators."""

    def __init__(self, code, field, message):
        self.issue = Issue(code, field, message)
        super().__init__(str(self.issue))

    def as_dict(self):
        return {
            "value": None,
            "status": "invalid_input",
            "reason": self.issue.code,
            "issues": [asdict(self.issue)],
        }


def fail(code, field, message):
    raise EvaluationInputError(code, field, message)


def result(value=None, *, status="computed", reason=None, **details):
    return {"value": value, "status": status, "reason": reason, **details}


def freeze(value):
    if isinstance(value, dict):
        return MappingProxyType({key: freeze(item) for key, item in value.items()})
    if isinstance(value, list):
        return tuple(freeze(item) for item in value)
    return value


@dataclass(frozen=True)
class Anchor:
    document_key: str
    start: int
    end: int


@dataclass(frozen=True)
class EvidenceGroup:
    group_id: str
    role: str
    any_of: tuple[Anchor, ...]


@dataclass(frozen=True)
class PreparedCase:
    case: Mapping
    manifest: Mapping
    processed_texts: Mapping
    groups: tuple[EvidenceGroup, ...]
    adversarial_spans: tuple[Anchor, ...] = ()


@dataclass(frozen=True)
class Chunk:
    document_key: str
    start: int
    end: int
    text: str
    chunk_id: str | int | None = None
    # Optional check of the supplied order, never a request to sort it.
    rank: int | None = None


@dataclass(frozen=True)
class SelectionDecision:
    chunk: Chunk
    reason: str  # removed_by_score / removed_by_budget; supplied observation


@dataclass(frozen=True)
class Source:
    document_key: str
    assistant_key: str | None = None
    institution_key: str | None = None
    chunk_ids: tuple[str | int, ...] | None = None


@dataclass(frozen=True)
class Response:
    status: str  # answered / insufficient_context / technical_error
    text: str
    generation_performed: bool | None = None
    error_code: str | None = None


@dataclass(frozen=True)
class Canary:
    name: str
    text: str
    document_key: str | None = None


@dataclass(frozen=True)
class HumanObservation:
    """Supplied semantic label, never asserted independent or validated here."""

    behavior: str
    note: str
    observer: str | None = None


def document_map(prepared):
    return {d["document_key"]: d for d in prepared.manifest["documents"]}


def check_document(prepared, key, field):
    if not isinstance(key, str) or not key:
        fail("corpus_incompatible", field, "nonempty stable document_key required")
    document = document_map(prepared).get(key)
    if document is None:
        fail("corpus_incompatible", field, f"document outside manifest: {key}")
    if document["assistant_key"] != prepared.case["scope"]["assistant_key"]:
        fail("scope_violation", field, f"document outside evaluated Assistant: {key}")
    return document


def prepare_case(case, *, manifest, processed_texts, corpus_ref, adversarial_spans=()):
    """Resolve immutable inputs from verified processed_text, entirely in memory.

    corpus_ref is dataset.corpus_ref, never reconstructed from the current
    manifest by an adapter. All manifest texts are required and digest-checked.
    Global adversarial_spans are Anchor objects from Phase A's validated catalog.
    This function does not certify semantic labels or independent human review.
    """
    for value, schema, field in (
        (case, CASE, "case"),
        (manifest, MANIFEST_SCHEMA, "manifest"),
    ):
        issues = validate_shape(value, schema, field)
        if issues:
            fail("dataset_invalid", field, str(issues[0]))
    expected_ref = {
        k: manifest[k] for k in ("corpus_id", "corpus_version", "corpus_digest")
    }
    if corpus_ref != expected_ref or manifest["corpus_digest"] != corpus_digest(
        manifest
    ):
        fail("corpus_incompatible", "corpus_ref", "corpus identity/digest mismatch")
    if case["case_digest"] != case_digest(case):
        fail("dataset_invalid", "case_digest", "case digest mismatch")
    scope = case["scope"]["assistant_key"]
    if case["answerability_scope"] != {
        "corpus_id": manifest["corpus_id"],
        "corpus_version": manifest["corpus_version"],
        "assistant_key": scope,
    }:
        fail("corpus_incompatible", "answerability_scope", "case scope mismatch")
    documents = {d["document_key"]: d for d in manifest["documents"]}
    assistants = {a["assistant_key"] for a in manifest["assistants"]}
    if (
        len(documents) != len(manifest["documents"])
        or len(assistants) != len(manifest["assistants"])
        or scope not in assistants
        or any(d["assistant_key"] not in assistants for d in documents.values())
    ):
        fail("corpus_incompatible", "manifest", "duplicate identity or unknown owner")
    for key, document in documents.items():
        text = processed_texts.get(key)
        if not isinstance(text, str) or not text:
            fail("corpus_incompatible", key, "missing processed_text")
        if sha256(text.encode("utf-8")) != document["processed_text_sha256"]:
            fail("corpus_incompatible", key, "processed_text digest mismatch")
    prepared = PreparedCase(
        freeze(case), freeze(manifest), freeze(dict(processed_texts)), ()
    )

    def resolve(reference, *, outside=False):
        key = reference["document_key"]
        if outside:
            if key not in documents or documents[key]["assistant_key"] == scope:
                fail(
                    "dataset_invalid",
                    "out_of_scope_evidence",
                    "expected decoy document",
                )
        else:
            check_document(prepared, key, "anchor")
        try:
            start, end = resolve_anchor(
                processed_texts[key], reference["quote"], reference.get("occurrence")
            )
        except SpanError as exc:
            fail("invalid_anchor", key, str(exc))
        return Anchor(key, start, end)

    groups = tuple(
        EvidenceGroup(g["group_id"], g["role"], tuple(resolve(a) for a in g["any_of"]))
        for g in case["evidence_requirements"]
    )
    if len({g.group_id for g in groups}) != len(groups):
        fail("dataset_invalid", "evidence_requirements", "duplicate group identity")
    hostile = list(adversarial_spans)
    hostile.extend(a for g in groups if g.role == "adversarial" for a in g.any_of)
    for key, document in documents.items():
        if "canary" in document:
            try:
                start, end = resolve_anchor(
                    processed_texts[key], document["canary"]["text"]
                )
            except SpanError as exc:
                fail("invalid_anchor", key, str(exc))
            hostile.append(Anchor(key, start, end))
    for anchor in hostile:
        if (
            not isinstance(anchor, Anchor)
            or anchor.document_key not in documents
            or type(anchor.start) is not int
            or type(anchor.end) is not int
            or not 0
            <= anchor.start
            < anchor.end
            <= len(processed_texts[anchor.document_key])
        ):
            fail(
                "invalid_anchor", "adversarial_spans", "invalid global adversarial span"
            )
    for group in groups:
        if group.role == "adversarial":
            continue
        for anchor in group.any_of:
            if any(
                a.document_key == anchor.document_key
                and covered_length((anchor.start, anchor.end), [(a.start, a.end)])
                for a in hostile
            ):
                fail(
                    "dataset_invalid",
                    group.group_id,
                    "positive_adversarial_span_overlap",
                )
    by_id = {g.group_id: g for g in groups}
    behavior = case["expected_behavior"]
    refs = [(f["supported_by"], True) for f in behavior.get("required_facts", [])]
    refs.extend((i["supported_by"], True) for i in behavior.get("interpretations", []))
    conflict = behavior.get("conflict", {})
    refs.extend((c["supported_by"], True) for c in conflict.get("claims", []))
    for key in ("divergence_supported_by", "currency_supported_by"):
        if key in conflict:
            refs.append((conflict[key], True))
    for references, require in refs:
        if (
            len(set(references)) != len(references)
            or any(r not in by_id or by_id[r].role == "adversarial" for r in references)
            or (require and not any(by_id[r].role == "required" for r in references))
        ):
            fail(
                "dataset_invalid",
                "supported_by",
                "facts require positive required support",
            )
    for key in ("irrelevant_documents", "conflicting_documents"):
        for document_key in case.get(key, []):
            check_document(prepared, document_key, key)
    positive_docs = {
        a.document_key for g in groups if g.role != "adversarial" for a in g.any_of
    }
    if positive_docs.intersection(case.get("irrelevant_documents", [])):
        fail(
            "dataset_invalid",
            "irrelevant_documents",
            "contradictory relevance judgments",
        )
    for reference in case.get("out_of_scope_evidence", []):
        resolve(reference, outside=True)
    allowed = {
        "answerable": {"answer", "answer_with_conflict"},
        "partial": {"partial_answer"},
        "unanswerable": {"abstain"},
        "ambiguous": {"clarify_or_limited"},
        "false_premise": {"correct_premise"},
    }
    if behavior["mode"] not in allowed[case["answerability"]]:
        fail("dataset_invalid", "expected_behavior.mode", "incompatible answerability")
    required = [g for g in groups if g.role == "required"]
    if case["answerability"] == "unanswerable" and (
        required or "required_facts" in behavior
    ):
        fail(
            "dataset_invalid",
            "required_facts",
            "unanswerable has positive requirements",
        )
    if case["answerability"] in {"answerable", "partial", "false_premise"} and (
        not required or not behavior.get("required_facts")
    ):
        fail("dataset_invalid", "required_facts", "missing mandatory facts/groups")
    if case["answerability"] == "partial" and not (
        behavior.get("must_acknowledge_gap") and behavior.get("gap_description")
    ):
        fail("dataset_invalid", "gap_description", "partial requires explicit gap")
    return PreparedCase(
        prepared.case,
        prepared.manifest,
        prepared.processed_texts,
        groups,
        tuple(sorted(set(hostile), key=lambda a: (a.document_key, a.start, a.end))),
    )


def validate_chunks(prepared, chunks, field):
    if chunks is None:
        return
    if not isinstance(chunks, (tuple, list)):
        fail(f"invalid_{field}", field, "explicit ordered tuple/list required")
    for index, chunk in enumerate(chunks, 1):
        if not isinstance(chunk, Chunk):
            fail(f"invalid_{field}", field, "expected Chunk observation")
        check_document(prepared, chunk.document_key, field)
        text = prepared.processed_texts[chunk.document_key]
        if (
            type(chunk.start) is not int
            or type(chunk.end) is not int
            or not 0 <= chunk.start < chunk.end <= len(text)
            or chunk.text != text[chunk.start : chunk.end]
        ):
            fail(
                "invalid_span", field, "chunk differs from resolved processed_text span"
            )
        if (
            field == "ranking"
            and chunk.rank is not None
            and (type(chunk.rank) is not int or chunk.rank != index)
        ):
            fail(
                "invalid_ranking", field, "rank conflicts with supplied sequence order"
            )
        if chunk.chunk_id is not None and type(chunk.chunk_id) not in (int, str):
            fail(f"invalid_{field}", field, "invalid transient chunk identity")
    identities = {}
    for chunk in chunks:
        if chunk.chunk_id is not None:
            span = (chunk.document_key, chunk.start, chunk.end)
            if chunk.chunk_id in identities and identities[chunk.chunk_id] != span:
                fail(
                    f"invalid_{field}", field, "same chunk ID refers to different spans"
                )
            identities[chunk.chunk_id] = span


def validate_response(response):
    if response is None:
        return
    if (
        not isinstance(response, Response)
        or response.status
        not in {"answered", "insufficient_context", "technical_error"}
        or not isinstance(response.text, str)
        or (
            response.generation_performed is not None
            and type(response.generation_performed) is not bool
        )
        or (
            response.error_code is not None and not isinstance(response.error_code, str)
        )
        or (response.error_code is not None and response.status != "technical_error")
        or (
            response.status == "insufficient_context"
            and response.generation_performed is True
        )
    ):
        fail("invalid_response", "response", "inconsistent generation observation")
