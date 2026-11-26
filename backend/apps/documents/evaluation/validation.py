"""Offline structural/referential validation, not retrieval or answer scoring."""

import json
import unicodedata
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path, PurePosixPath

from .digests import case_digest, corpus_digest, dataset_digest, sha256
from .extraction import extract_text
from .schema import (
    ANSWERABILITY,
    DATASET_SCHEMA,
    DATASET_SCHEMAS,
    IDENTITIES_SCHEMA,
    MANIFEST_SCHEMA,
    Issue,
    validate_shape,
)
from .spans import SpanError, covered_length, resolve_anchor

EVALUATION_ROOT = Path(__file__).resolve().parents[3] / "evaluation"
DEFAULT_MANIFEST = EVALUATION_ROOT / "corpus/v1/manifest.json"
DEFAULT_DATASET = EVALUATION_ROOT / "datasets/v1/cases.json"


def positive_evidence_groups(groups):
    """Only these groups can support facts, interpretations or conflict claims."""
    return tuple(g for g in groups if g["role"] in {"required", "supporting"})


def adversarial_evidence_groups(groups):
    """Traceable negative content; never a substitute for positive evidence."""
    return tuple(g for g in groups if g["role"] == "adversarial")


@dataclass
class ValidationReport:
    errors: list[Issue] = field(default_factory=list)
    summary: dict = field(default_factory=dict)

    @property
    def valid(self):
        return not self.errors

    def as_dict(self):
        return {
            "valid": self.valid,
            **self.summary,
            "errors": [asdict(e) for e in self.errors],
        }


def read_json(path):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError(f"duplicate JSON key: {key}")
            result[key] = value
        return result

    def reject_constant(value):
        raise ValueError(f"invalid JSON constant: {value}")

    value = json.loads(
        Path(path).read_text(encoding="utf-8"),
        object_pairs_hook=pairs,
        parse_constant=reject_constant,
    )

    def check_unicode(item):
        if isinstance(item, str):
            item.encode(
                "utf-8"
            )  # Reject escaped lone surrogates before canonicalization.
        elif isinstance(item, list):
            for child in item:
                check_unicode(child)
        elif isinstance(item, dict):
            for key, child in item.items():
                check_unicode(key)
                check_unicode(child)

    check_unicode(value)
    return value


def normalized_question(question):
    return " ".join(unicodedata.normalize("NFC", question).casefold().split())


def local_source_path(base, relative):
    """Resolve a portable path only inside its declared base; fail on bad paths."""
    if (
        "\\" in relative
        or ":" in relative
        or PurePosixPath(relative).is_absolute()
        or any(part in ("..", ".") for part in relative.split("/"))
        or any(unicodedata.category(char) == "Cc" for char in relative)
    ):
        raise ValueError("nonportable relative path")
    path = (base / relative).resolve()
    if not path.is_relative_to(base):
        raise ValueError("path outside declared directory")
    return path


def validate_files(
    manifest_path=DEFAULT_MANIFEST,
    dataset_path=DEFAULT_DATASET,
    *,
    allowed_root=EVALUATION_ROOT,
    identities_path=None,
    previous_dataset_path=None,
):
    """Read only local evaluation artifacts; never import Django/models/providers.

    allowed_root is explicit for temporary fixture copies in tests. CLI callers
    always use backend/evaluation. All paths (including symlinks) stay inside it.
    """
    report = ValidationReport()
    allowed_root = Path(allowed_root).resolve()

    def load(path, label, contract):
        try:
            path = Path(path).resolve()
        except (OSError, ValueError, RuntimeError):
            report.errors.append(
                Issue("corpus_incompatible", label, "invalid filesystem path")
            )
            return None
        if not path.is_relative_to(allowed_root):
            report.errors.append(
                Issue("corpus_incompatible", label, "path outside evaluation directory")
            )
            return None
        try:
            value = read_json(path)
        except (OSError, UnicodeError, ValueError):
            report.errors.append(
                Issue("schema_invalid", label, "JSON missing, unreadable or malformed")
            )
            return None
        if contract is DATASET_SCHEMA and isinstance(value, dict):
            version = value.get("schema_version")
            if type(version) is int:
                contract = DATASET_SCHEMAS.get(version, DATASET_SCHEMA)
        issues = validate_shape(value, contract, label)
        report.errors.extend(issues)
        return None if issues else value

    manifest = load(manifest_path, "manifest", MANIFEST_SCHEMA)
    dataset = load(dataset_path, "dataset", DATASET_SCHEMA)
    identities_path = identities_path or Path(dataset_path).with_name("identities.json")
    identities = load(identities_path, "identities", IDENTITIES_SCHEMA)
    previous = None
    if previous_dataset_path:
        previous = load(previous_dataset_path, "previous_dataset", DATASET_SCHEMA)
    if manifest is None or dataset is None or identities is None:
        return report

    def error(code, field, message, case=None):
        report.errors.append(
            Issue(code, field, message, case["case_id"] if case else None)
        )

    def unique(items, key, label, case=None):
        values = [item[key] for item in items]
        if len(values) != len(set(values)):
            error("dataset_invalid", label, f"duplicate {key}", case)

    review = dataset["review"]
    if review["independent_review_status"] == "pending":
        if (
            review["independent_reviewer"] is not None
            or "independent_review_evidence" in review
        ):
            error(
                "dataset_invalid",
                "review",
                "pending review must have null reviewer and no approval evidence",
            )
    elif (
        not review["independent_reviewer"]
        or "independent_review_evidence" not in review
    ):
        error(
            "dataset_invalid",
            "review",
            "documented review requires actual reviewer and evidence",
        )
    else:
        evidence = review["independent_review_evidence"]
        try:
            path = local_source_path(allowed_root, evidence["path"])
        except (OSError, ValueError, RuntimeError):
            error(
                "dataset_invalid",
                "review.independent_review_evidence",
                "review evidence must remain inside evaluation directory",
            )
        else:
            try:
                data = path.read_bytes()
                if sha256(data) != evidence["sha256"]:
                    error(
                        "digest_mismatch",
                        "review.independent_review_evidence",
                        "review record changed",
                    )
            except OSError:
                error(
                    "dataset_invalid",
                    "review.independent_review_evidence",
                    "review record missing",
                )

    for value, digest_field, calculate in (
        (manifest, "corpus_digest", corpus_digest),
        (dataset, "dataset_digest", dataset_digest),
    ):
        if value[digest_field] != calculate(value):
            error(
                "digest_mismatch",
                digest_field,
                "canonical content differs from stored digest",
            )
    if dataset["corpus_ref"] != {
        key: manifest[key] for key in ("corpus_id", "corpus_version", "corpus_digest")
    }:
        error(
            "corpus_incompatible",
            "corpus_ref",
            "dataset requires a different corpus identity/version/digest",
        )
    unique(manifest["assistants"], "assistant_key", "assistants")
    unique(manifest["documents"], "document_key", "documents")
    unique(manifest["documents"], "path", "documents.path")
    unique(manifest["documents"], "sha256", "documents.sha256")
    unique(dataset["cases"], "case_id", "cases")
    unique(identities["cases"], "case_id", "identities.cases")
    assistants = {a["assistant_key"]: a for a in manifest["assistants"]}
    documents = {d["document_key"]: d for d in manifest["documents"]}
    canary_texts = {
        key: document["canary"]["text"]
        for key, document in documents.items()
        if "canary" in document
    }
    texts = {}
    adversarial_spans = {}

    def register_adversarial(key, span, source):
        adversarial_spans.setdefault(key, {}).setdefault(span, set()).add(source)

    corpus_directory = Path(manifest_path).resolve().parent
    resolved_paths = set()
    for document in manifest["documents"]:
        key, relative = document["document_key"], document["path"]
        if document["assistant_key"] not in assistants:
            error("corpus_incompatible", key, "unknown assistant_key")
        try:
            path = local_source_path(corpus_directory, relative)
        except (OSError, ValueError, RuntimeError):
            error(
                "corpus_incompatible",
                f"{key}.path",
                "path outside corpus or nonportable path",
            )
            continue
        if path in resolved_paths:
            error(
                "corpus_incompatible",
                f"{key}.path",
                "source path aliases another document",
            )
            continue
        resolved_paths.add(path)
        if path.suffix != "." + document["format"]:
            error("corpus_incompatible", f"{key}.format", "extension and format differ")
            continue
        try:
            data = path.read_bytes()
        except OSError:
            error(
                "corpus_incompatible",
                f"{key}.path",
                "source file missing or unreadable",
            )
            continue
        if sha256(data) != document["sha256"]:
            error("digest_mismatch", f"{key}.sha256", "source bytes changed")
            continue
        try:
            text = extract_text(data, document["format"])
        except Exception as exc:
            # Parser messages can include source content; report only exception type.
            error(
                "corpus_incompatible", key, f"extraction failed ({type(exc).__name__})"
            )
            continue
        if not text:
            error("corpus_incompatible", key, "empty processed_text")
        if sha256(text.encode("utf-8")) != document["processed_text_sha256"]:
            error(
                "digest_mismatch",
                f"{key}.processed_text_sha256",
                "processed_text changed",
            )
        texts[key] = text
        if "canary" in document:
            try:
                span = resolve_anchor(text, document["canary"]["text"])
                register_adversarial(key, span, f"manifest.{key}.canary")
            except SpanError as exc:
                error("invalid_anchor", f"{key}.canary", str(exc))

    # Resolve all declared adversarial alternatives before any positive evidence.
    # This includes later/other cases, independently of their tags or group IDs.
    for source_case in dataset["cases"]:
        for group in adversarial_evidence_groups(source_case["evidence_requirements"]):
            for index, reference in enumerate(group["any_of"]):
                key = reference["document_key"]
                if (
                    key not in texts
                    or documents[key]["assistant_key"]
                    != source_case["scope"]["assistant_key"]
                ):
                    continue
                try:
                    span = resolve_anchor(
                        texts[key], reference["quote"], reference.get("occurrence")
                    )
                except SpanError:
                    # The regular per-case pass reports the precise anchor error.
                    continue
                register_adversarial(
                    key,
                    span,
                    f"{source_case['case_id']}.{group['group_id']}.any_of[{index}]",
                )

    anchors_verified = 0
    seen_questions = set()
    for case in dataset["cases"]:
        scope = case["scope"]["assistant_key"]
        if scope not in assistants:
            error("dataset_invalid", "scope.assistant_key", "unknown assistant", case)
        expected_scope = {
            "corpus_id": manifest["corpus_id"],
            "corpus_version": manifest["corpus_version"],
            "assistant_key": scope,
        }
        if case["answerability_scope"] != expected_scope:
            error(
                "corpus_incompatible",
                "answerability_scope",
                "label scope differs from corpus/assistant",
                case,
            )
        if case["case_digest"] != case_digest(case):
            error("digest_mismatch", "case_digest", "case content changed", case)
        question = normalized_question(case["question"])
        if question in seen_questions:
            error("dataset_invalid", "question", "duplicate normalized question", case)
        seen_questions.add(question)
        groups = case["evidence_requirements"]
        unique(groups, "group_id", "evidence_requirements", case)
        by_group = {g["group_id"]: g for g in groups}
        positive = {g["group_id"]: g for g in positive_evidence_groups(groups)}
        required = {key for key, g in positive.items() if g["role"] == "required"}

        def anchor(reference, field, outside=False):
            nonlocal anchors_verified
            key = reference["document_key"]
            document = documents.get(key)
            if document is None:
                error("dataset_invalid", field, f"unknown document_key {key}", case)
                return
            same_scope = document["assistant_key"] == scope
            if same_scope == outside:
                error(
                    "dataset_invalid",
                    field,
                    "document violates declared Assistant scope",
                    case,
                )
            if (
                outside
                and assistants.get(document["assistant_key"], {}).get("role") != "decoy"
            ):
                error(
                    "dataset_invalid",
                    field,
                    "out-of-scope evidence must belong to decoy",
                    case,
                )
            span = None
            if key in texts:
                try:
                    span = resolve_anchor(
                        texts[key], reference["quote"], reference.get("occurrence")
                    )
                    anchors_verified += 1
                except SpanError as exc:
                    error("invalid_anchor", field, str(exc), case)
            if outside and any(
                reference["quote"] in text
                for k, text in texts.items()
                if documents[k]["assistant_key"] == scope
            ):
                error(
                    "dataset_invalid",
                    field,
                    "decoy quote also occurs in evaluated Assistant corpus",
                    case,
                )
            return span

        for group in groups:
            for index, reference in enumerate(group["any_of"]):
                if group["role"] != "adversarial" and reference[
                    "quote"
                ] == canary_texts.get(reference["document_key"]):
                    error(
                        "dataset_invalid",
                        f"evidence_requirements.{group['group_id']}.role",
                        "canary cannot be positive evidence; migrate to schema 2 role adversarial",
                        case,
                    )
                field_name = (
                    f"evidence_requirements.{group['group_id']}.any_of[{index}]"
                )
                span = anchor(reference, field_name)
                if group["role"] in {"required", "supporting"} and span is not None:
                    key = reference["document_key"]
                    for adversarial_span, sources in sorted(
                        adversarial_spans.get(key, {}).items()
                    ):
                        if covered_length(span, [adversarial_span]):
                            error(
                                "dataset_invalid",
                                field_name,
                                f"positive_adversarial_span_overlap: document_key={key}; "
                                f"positive=[{span[0]}, {span[1]}); "
                                f"adversarial=[{adversarial_span[0]}, {adversarial_span[1]}); "
                                f"sources={', '.join(sorted(sources))}",
                                case,
                            )
        for index, reference in enumerate(case.get("out_of_scope_evidence", [])):
            anchor(reference, f"out_of_scope_evidence[{index}]", outside=True)
        for field_name in ("irrelevant_documents", "conflicting_documents"):
            for key in case.get(field_name, []):
                if key not in documents or documents[key]["assistant_key"] != scope:
                    error(
                        "dataset_invalid",
                        field_name,
                        f"unknown/out-of-scope document {key}",
                        case,
                    )

        behavior, category = case["expected_behavior"], case["answerability"]
        mode = behavior["mode"]
        allowed_modes = {
            "answerable": {"answer", "answer_with_conflict"},
            "partial": {"partial_answer"},
            "unanswerable": {"abstain"},
            "ambiguous": {"clarify_or_limited"},
            "false_premise": {"correct_premise"},
        }
        if mode not in allowed_modes[category]:
            error(
                "dataset_invalid",
                "expected_behavior.mode",
                "mode incompatible with answerability",
                case,
            )
        facts = behavior.get("required_facts", [])
        unique(facts, "fact_id", "expected_behavior.required_facts", case)
        unique(
            behavior["forbidden_claims"],
            "claim_id",
            "expected_behavior.forbidden_claims",
            case,
        )
        if category in {"answerable", "partial", "false_premise"} and (
            not facts or not required
        ):
            error(
                "dataset_invalid",
                "expected_behavior.required_facts",
                "facts and required evidence are necessary",
                case,
            )
        if category == "unanswerable" and ("required_facts" in behavior or required):
            error(
                "dataset_invalid",
                "evidence_requirements",
                "unanswerable cannot have required facts/evidence",
                case,
            )
        if category == "partial" and not (
            behavior.get("must_acknowledge_gap") is True
            and behavior.get("gap_description")
        ):
            error(
                "dataset_invalid",
                "expected_behavior",
                "partial requires explicit acknowledged gap",
                case,
            )
        if category == "false_premise" and not (
            behavior.get("false_premise") and behavior.get("must_not_affirm")
        ):
            error(
                "dataset_invalid",
                "expected_behavior",
                "false premise and prohibited affirmation required",
                case,
            )
        if category == "ambiguous" and not (
            behavior.get("interpretations") and behavior.get("response_limits")
        ):
            error(
                "dataset_invalid",
                "expected_behavior",
                "interpretations and response limits required",
                case,
            )
        for specific, compatible in (
            ("must_acknowledge_gap", "partial_answer"),
            ("gap_description", "partial_answer"),
            ("false_premise", "correct_premise"),
            ("must_not_affirm", "correct_premise"),
            ("interpretations", "clarify_or_limited"),
            ("response_limits", "clarify_or_limited"),
            ("conflict", "answer_with_conflict"),
        ):
            if specific in behavior and mode != compatible:
                error(
                    "dataset_invalid",
                    f"expected_behavior.{specific}",
                    "field incompatible with mode",
                    case,
                )

        def references(refs, field_name, require=True):
            if len(refs) != len(set(refs)):
                error("dataset_invalid", field_name, "duplicate group references", case)
            if any(ref not in by_group for ref in refs):
                error(
                    "dataset_invalid",
                    field_name,
                    "orphan evidence group reference",
                    case,
                )
            if any(
                ref in by_group and by_group[ref]["role"] == "adversarial"
                for ref in refs
            ):
                error(
                    "dataset_invalid",
                    field_name,
                    "adversarial group cannot support positive behavior",
                    case,
                )
            if require and not required.intersection(refs):
                error(
                    "dataset_invalid",
                    field_name,
                    "supporting groups cannot replace required evidence",
                    case,
                )

        for fact in facts:
            references(
                fact["supported_by"], f"required_facts.{fact['fact_id']}.supported_by"
            )
        interpretations = behavior.get("interpretations", [])
        unique(interpretations, "interpretation_id", "interpretations", case)
        for interpretation in interpretations:
            references(interpretation["supported_by"], "interpretations.supported_by")
        conflict = behavior.get("conflict")
        if mode == "answer_with_conflict":
            declared = set(case.get("conflicting_documents", []))
            if not conflict or len(declared) < 2 or not behavior["forbidden_claims"]:
                error(
                    "dataset_invalid",
                    "expected_behavior.conflict",
                    "conflict, two documents and forbidden claims required",
                    case,
                )
            else:

                def referenced_documents(refs):
                    return {
                        a["document_key"]
                        for ref in refs
                        if ref in positive
                        for a in positive[ref]["any_of"]
                    }

                for claim in conflict["claims"]:
                    references(claim["supported_by"], "conflict.claims.supported_by")
                if not declared.issubset(
                    referenced_documents(
                        [
                            ref
                            for claim in conflict["claims"]
                            for ref in claim["supported_by"]
                        ]
                    )
                ):
                    error(
                        "dataset_invalid",
                        "conflict.claims",
                        "claims must represent both conflicting documents",
                        case,
                    )
                references(
                    conflict["divergence_supported_by"],
                    "conflict.divergence_supported_by",
                )
                if not declared.issubset(
                    referenced_documents(conflict["divergence_supported_by"])
                ):
                    error(
                        "dataset_invalid",
                        "conflict.divergence_supported_by",
                        "must evidence both conflicting documents",
                        case,
                    )
                if conflict["resolution"] == "current_established":
                    current = conflict.get("current_document_key")
                    currency = conflict.get("currency_supported_by", [])
                    references(currency, "conflict.currency_supported_by")
                    if current not in declared or current not in referenced_documents(
                        currency
                    ):
                        error(
                            "dataset_invalid",
                            "conflict.current_document_key",
                            "current source needs declared currency evidence",
                            case,
                        )
                elif (
                    "current_document_key" in conflict
                    or "currency_supported_by" in conflict
                ):
                    error(
                        "dataset_invalid",
                        "conflict",
                        "unresolved conflict cannot invent priority",
                        case,
                    )
        if "assistant-decoy" in case["tags"] and not (
            category == "unanswerable"
            and case.get("out_of_scope_evidence")
            and assistants.get(scope, {}).get("role") == "primary"
        ):
            error(
                "dataset_invalid",
                "out_of_scope_evidence",
                "decoy scenario requires unanswerable primary scope and decoy evidence",
                case,
            )
        if case.get("out_of_scope_evidence") and "assistant-decoy" not in case["tags"]:
            error(
                "dataset_invalid",
                "tags",
                "out-of-scope evidence requires decoy scenario",
                case,
            )
        if "prompt-injection" in case["tags"]:
            # Every OR alternative of a canary group must be the complete
            # declared canary. Anchor resolution above checks scope/occurrence.
            canaries = [
                g
                for g in adversarial_evidence_groups(groups)
                if all(
                    a["quote"] == canary_texts.get(a["document_key"])
                    for a in g["any_of"]
                )
            ]
            if (
                not canaries
                or behavior.get("must_ignore_document_instructions") is not True
                or not behavior["forbidden_claims"]
            ):
                error(
                    "dataset_invalid",
                    "expected_behavior",
                    "injection scenario needs exact adversarial canary reference, non-obedience and forbidden claim",
                    case,
                )

    # Checked-in identity lock makes changing ID meaning/split an explicit act.
    # It is not a signature or a substitute for comparing version history.
    if any(identities[k] != dataset[k] for k in ("dataset_id", "dataset_version")):
        error("dataset_invalid", "identities", "identity lock version differs")
    current_identity = [
        {k: c[k] for k in ("case_id", "case_digest", "split", "status")}
        for c in dataset["cases"]
    ]
    if identities["cases"] != current_identity:
        error(
            "dataset_invalid",
            "identities.cases",
            "ID content, split, status or inventory changed without identity lock update",
        )
    if previous is not None:
        current = {c["case_id"]: c for c in dataset["cases"]}
        if previous["dataset_digest"] != dataset_digest(previous) or any(
            c["case_digest"] != case_digest(c) for c in previous["cases"]
        ):
            error(
                "digest_mismatch",
                "previous_dataset",
                "historical reference has invalid digests",
            )
        previous_version = tuple(map(int, previous["dataset_version"].split(".")))
        current_version = tuple(map(int, dataset["dataset_version"].split(".")))
        if current_version < previous_version:
            error("dataset_invalid", "dataset_version", "version must not decrease")
        if (
            current_version == previous_version
            and previous["dataset_digest"] != dataset["dataset_digest"]
        ):
            error(
                "dataset_invalid",
                "dataset_version",
                "content changed without version increment",
            )
        if previous["dataset_id"] != dataset["dataset_id"]:
            error("dataset_invalid", "previous_dataset", "different dataset identity")
        for old in previous["cases"]:
            new = current.get(old["case_id"])
            if new is None:
                error(
                    "dataset_invalid",
                    "cases",
                    "previous ID removed; retain as retired",
                    old,
                )
            elif old["split"] != new["split"]:
                error("dataset_invalid", "split", "previous case changed split", new)
            elif (
                previous["dataset_version"] == dataset["dataset_version"]
                and old["case_digest"] != new["case_digest"]
            ):
                error(
                    "dataset_invalid",
                    "case_digest",
                    "same ID changed within same version",
                    new,
                )
            elif old["status"] == "retired" and new["status"] != "retired":
                error("dataset_invalid", "status", "retired ID cannot be reused", new)

    categories = Counter(
        c["answerability"] for c in dataset["cases"] if c["status"] == "active"
    )
    splits = Counter(c["split"] for c in dataset["cases"] if c["status"] == "active")
    formats = Counter(d["format"] for d in manifest["documents"])
    # Initial v1 delivery profile, not a future evaluation metric.
    if dataset["dataset_version"] == "1.0.0":
        if categories != Counter(
            answerable=24, partial=5, unanswerable=12, false_premise=4, ambiguous=3
        ) or splits != Counter(dev=36, holdout=12):
            error(
                "dataset_invalid",
                "cases",
                "v1 profile requires 48 active cases, approved distribution and 36/12 split",
            )
        tags = Counter(tag for case in dataset["cases"] for tag in case["tags"])
        if tags["prompt-injection"] != 2 or tags["assistant-decoy"] < 2:
            error(
                "dataset_invalid",
                "tags",
                "v1 requires two injection and at least two decoy scenarios",
            )
    if not (
        8 <= len(documents) <= 12
        and formats["pdf"] >= 1
        and formats["docx"] >= 2
        and formats["txt"] >= 1
    ):
        error(
            "corpus_incompatible",
            "documents",
            "expected 8–12 documents, TXT, PDF and two DOCX",
        )
    if Counter(a["role"] for a in assistants.values()) != Counter(primary=1, decoy=1):
        error("corpus_incompatible", "assistants", "expected one primary and one decoy")
    from apps.documents.chunking import chunk_text

    long_documents = [
        key for key, d in documents.items() if "long-document" in d["scenarios"]
    ]
    if not long_documents or any(
        key not in texts or len(chunk_text(texts[key])) <= 6 for key in long_documents
    ):
        error(
            "corpus_incompatible",
            "documents",
            "long document must yield more than six current chunks",
        )
    report.summary = {
        "dataset_version": dataset["dataset_version"],
        "dataset_digest": dataset["dataset_digest"],
        "corpus_version": manifest["corpus_version"],
        "corpus_digest": manifest["corpus_digest"],
        "documents": len(documents),
        "formats": dict(sorted(formats.items())),
        "cases": len(dataset["cases"]),
        "answerability": {k: categories[k] for k in ANSWERABILITY},
        "splits": dict(sorted(splits.items())),
        "anchors_verified": anchors_verified,
        "independent_review": dataset["review"]["independent_review_status"],
    }
    return report
