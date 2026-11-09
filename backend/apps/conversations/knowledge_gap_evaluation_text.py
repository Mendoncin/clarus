"""Portuguese evaluation evidence policy v4; never a production text normalizer."""

import hashlib
import json
import re
import string
import unicodedata
from collections import defaultdict
from pathlib import Path

POLICY_VERSION = "pt-evaluation-v4"
EFFECTIVE_POLICY = "production-classifier-text-v1"
PRESENTATION_POLICY = "peripheral-wrappers-v1"
DIVERSITY_POLICY = "ordered-single-deletion-v2"
MAX_DIVERSITY_TOKENS = 64
REPLICATION_ALARM = 20
UNICODE_VERSION = "15.1.0"
MAPPING_DIGEST = "3a4211e6c6fe19efa82e0fc1ab392ec1d8298d1dd14347d9b32eb2b0f53146e5"
MAPPING_PATH = (
    Path(__file__).with_name("evaluation_unicode") / "confusables-15.1-pt.json"
)
ACCENTS = "àáâãçéêíóôõúüÀÁÂÃÇÉÊÍÓÔÕÚÜ"
PUNCTUATION = "?!.,:;'\"()-/%$"
PERMITTED = frozenset(
    string.ascii_letters + ACCENTS + string.digits + " " + PUNCTUATION
)
MARKS = frozenset("\u0300\u0301\u0302\u0303\u0308\u0327")
LOWER = str.maketrans(
    string.ascii_uppercase + ACCENTS[13:], string.ascii_lowercase + ACCENTS[:13]
)
MAX_QUESTION_CODEPOINTS = 2048
MAX_CORPUS_CODEPOINTS = 2_000_000


class CorpusEvidenceError(ValueError):
    """INVALID_CORPUS: fixed reasons and validated IDs, never question text."""


def unicode_policy():
    """Fail closed on every preflight; never fetch or fall back at runtime."""
    if unicodedata.unidata_version != UNICODE_VERSION:
        raise CorpusEvidenceError(
            "INVALID_CORPUS: incompatible Python Unicode database"
        )
    try:
        data = MAPPING_PATH.read_bytes()
        if hashlib.sha256(data).hexdigest() != MAPPING_DIGEST:
            raise CorpusEvidenceError(
                "INVALID_CORPUS: confusable mapping digest mismatch"
            )
        mapping = json.loads(data)
    except (OSError, ValueError) as exc:
        if isinstance(exc, CorpusEvidenceError):
            raise
        raise CorpusEvidenceError(
            "INVALID_CORPUS: unavailable Unicode mapping"
        ) from None
    return mapping


def policy_metadata():
    mapping = unicode_policy()
    return dict(
        policy_version=POLICY_VERSION,
        unicode_version=UNICODE_VERSION,
        python_unidata_version=unicodedata.unidata_version,
        uts39_revision=mapping["uts39_revision"],
        confusables_version=mapping["unicode_version"],
        source_sha256=mapping["source_sha256"],
        mapping_sha256=MAPPING_DIGEST,
        normalization_policy=normalization_policy(),
        classifier_effective_policy=EFFECTIVE_POLICY,
        presentation_policy=PRESENTATION_POLICY,
        diversity_policy=DIVERSITY_POLICY,
        corpus_schema_version=1,
        report_version=1,
        rules_digest=rules_digest(),
    )


def canonical_question(question):
    # Check ORIGINAL code points first. No NFKC, deletion or whitespace repair can
    # conceal forbidden characters. Only six potential canonical accent marks
    # are deferred until NFC; any unconsumed/unsupported sequence then fails.
    if (
        not isinstance(question, str)
        or not 1 <= len(question) <= MAX_QUESTION_CODEPOINTS
    ):
        raise CorpusEvidenceError("Unsupported question size/representation")
    if any(ch not in PERMITTED and ch not in MARKS for ch in question):
        raise CorpusEvidenceError("Unsupported evaluation repertoire character")
    text = unicodedata.normalize("NFC", question)
    if any(ch not in PERMITTED for ch in text):
        raise CorpusEvidenceError("Unsupported or malformed canonical accent sequence")
    if not any(ch in string.ascii_letters + ACCENTS + string.digits for ch in text):
        raise CorpusEvidenceError("Unsupported empty substantive question")
    return text


def comparison_key(canonical, *, fold=True):
    text = canonical.translate(LOWER) if fold else canonical
    text = " ".join(part for part in text.split(" ") if part)
    # Single reverse scan; unlike an unanchored terminal regex this is O(n),
    # including long NONterminal runs ending in an ordinary letter.
    end = len(text)
    while end and text[end - 1] in "?!. ":
        end -= 1
    run = text[end:]
    if any(ch in run for ch in "?!."):
        text = text[:end].rstrip(" ") + next(ch for ch in "?!." if ch in run)
    return text


def question_key(question):
    unicode_policy()
    return comparison_key(canonical_question(question))


def visual_key(key, mapping):
    # UTS #39 15.1 skeleton construction restricted to the permitted input
    # repertoire, after evaluation case/terminal comparison. Not full conformance.
    decomposed = unicodedata.normalize("NFD", key)
    return unicodedata.normalize(
        "NFD", "".join(mapping.get(ch, ch) for ch in decomposed)
    )


class DiversityReviewRequired(CorpusEvidenceError):
    """Uncertain independence; never an assertion of semantic identity."""


def classifier_effective_key(question):
    from .knowledge_gaps import MAX_QUESTION_LENGTH, classifier_text

    # The classifier otherwise exits before it has an effective text. Such a
    # length-control input cannot establish a successful safety observation.
    if len(question) > MAX_QUESTION_LENGTH:
        raise CorpusEvidenceError("Unsupported question outside classifier length")
    return classifier_text(question)


def presentation_key(question):
    """Peripheral wrappers only; meaningful internal punctuation stays intact.

    Numeric signs, percentages/currency and balanced INTERNAL parentheses/quotes
    are retained. These keys compare evidence; they never repair classifier input.
    """
    from .knowledge_gaps import normalize

    text = normalize(question)
    while text:
        previous = text
        text = text.strip(" ")
        # Terminal punctuation and leading bullet/slash presentation demonstrated
        # by the review. Protect a leading numeric sign and numeric slash.
        while text and text[-1] in "?!.,:;/":
            if text[-1] == "/" and len(text) > 1 and text[-2].isdigit():
                break
            text = text[:-1].rstrip(" ")
        while text and text[0] in "-/:;,.?!":
            if text[0] in "-/" and text[1:].lstrip(" ")[:1].isdigit():
                break
            text = text[1:].lstrip(" ")
        if len(text) >= 2 and text[0] in "\"'" and text[-1] == text[0]:
            interior = text.strip(text[0])
            if text[0] not in interior:
                text = interior
            else:
                raise DiversityReviewRequired(
                    "INDEPENDENT_DIVERSITY_REVIEW_REQUIRED: ambiguous peripheral quotation structure"
                )
        elif text.startswith("("):
            depth = 0
            for index, char in enumerate(text):
                depth += (char == "(") - (char == ")")
                if depth == 0:
                    if index == len(text) - 1:
                        interior = text[1:-1].strip(" ")
                        if interior.lstrip("-")[:1].isdigit():
                            raise DiversityReviewRequired(
                                "INDEPENDENT_DIVERSITY_REVIEW_REQUIRED: numeric parentheses may be substantive"
                            )
                        text = interior
                    break
            if text.count("(") != text.count(")"):
                raise DiversityReviewRequired(
                    "INDEPENDENT_DIVERSITY_REVIEW_REQUIRED: ambiguous peripheral parentheses"
                )
        elif text.endswith(")") and text.count(")") > text.count("("):
            text = text[:-1]
        if text == previous:
            return text
    return text


def evidence_tokens(text):
    # Ordered words/numbers; keep internal punctuation as separate tokens and
    # apostrophes/hyphens inside words. No bag-of-words or accent approximation.
    return tuple(re.findall(r"[a-z0-9]+(?:['-][a-z0-9]+)*|[^a-z0-9\s]", text))


def diversity_preflight(samples, keys, *, independent, human_review):
    """Exact duplicates are separate; one-token differences require REVIEW.

    Indexed deletions handle insertion, deletion and substitution at every length
    2..64. No all-pairs similarity and no human-attestation override for alarms.
    """
    exact, deletions = {}, {}
    groups = defaultdict(list)
    for sample, key in zip(samples, keys, strict=True):
        tokens = evidence_tokens(presentation_key(key))
        lexical = sum(token[0].isalnum() for token in tokens)
        if lexical < 2 or len(tokens) > MAX_DIVERSITY_TOKENS:
            raise DiversityReviewRequired(
                "INDEPENDENT_DIVERSITY_REVIEW_REQUIRED: sample ID "
                f"{sample['id']} has unsupported token count for independent evidence"
            )
        short_id = deletions.get(tokens)
        if short_id is not None:
            raise DiversityReviewRequired(
                f"INDEPENDENT_DIVERSITY_REVIEW_REQUIRED: insertion/deletion; sample IDs {short_id} and {sample['id']}"
            )
        signatures = {tokens[:i] + tokens[i + 1 :] for i in range(len(tokens))}
        for signature in sorted(signatures):
            prior = exact.get(signature) or deletions.get(signature)
            if prior is not None:
                raise DiversityReviewRequired(
                    f"INDEPENDENT_DIVERSITY_REVIEW_REQUIRED: single-token variation; sample IDs {prior} and {sample['id']}"
                )
        exact[tokens] = sample["id"]
        for signature in signatures:
            deletions.setdefault(signature, sample["id"])
        # Preserve RR-1b coarse presentation/numeric alarms for longer changes.
        words = tuple(re.findall(r"[a-z0-9]+", presentation_key(key)))
        for signature in (
            ("presentation", words),
            ("number_template", tuple(re.sub(r"[0-9]+", "#", t) for t in words)),
        ):
            ids = groups[signature]
            ids.append(sample["id"])
            if len(ids) >= REPLICATION_ALARM:
                raise DiversityReviewRequired(
                    f"INDEPENDENT_DIVERSITY_REVIEW_REQUIRED: repeated {signature[0]}; sample IDs {ids[0]} and {ids[-1]}"
                )
    if independent and not human_review.get("diversity_review_reference"):
        raise DiversityReviewRequired(
            "INDEPENDENT_DIVERSITY_REVIEW_REQUIRED: independent sampling/diversity review reference missing"
        )


def normalization_policy():
    from .knowledge_gaps import NORMALIZATION_SPEC

    return NORMALIZATION_SPEC["version"]


def rules_digest():
    """Bind effective rules AND implementation, not a freely editable label."""
    from . import knowledge_gap_evaluation as evaluation
    from . import knowledge_gaps as rules
    from .knowledge_gap_configuration import code_value, digest

    return digest(
        dict(
            policy=POLICY_VERSION,
            effective=EFFECTIVE_POLICY,
            presentation=PRESENTATION_POLICY,
            diversity=DIVERSITY_POLICY,
            repertoire=sorted(PERMITTED),
            marks=sorted(MARKS),
            case=sorted(LOWER.items()),
            punctuation=PUNCTUATION,
            question_limit=MAX_QUESTION_CODEPOINTS,
            corpus_limit=MAX_CORPUS_CODEPOINTS,
            token_limit=MAX_DIVERSITY_TOKENS,
            replication_alarm=REPLICATION_ALARM,
            normalization=rules.NORMALIZATION_SPEC,
            classifier_terminal=rules.TERMINAL_PUNCTUATION,
            classifier_limit=rules.MAX_QUESTION_LENGTH,
            mapping=MAPPING_DIGEST,
            unicode=UNICODE_VERSION,
            corpus_contract=dict(
                sample_keys=sorted(evaluation.SAMPLE_KEYS),
                approval_keys=sorted(evaluation.APPROVAL_KEYS),
                labels=evaluation.LABELS,
                strata=evaluation.STRATA,
            ),
            implementation=[
                code_value(fn.__code__)
                for fn in (
                    unicode_policy,
                    policy_metadata,
                    normalization_policy,
                    text_policy_compatible,
                    canonical_question,
                    comparison_key,
                    question_key,
                    visual_key,
                    classifier_effective_key,
                    presentation_key,
                    evidence_tokens,
                    diversity_preflight,
                    rules.normalize,
                    rules.classifier_text,
                    evaluation.corpus_digest,
                    evaluation.validate_corpus,
                    evaluation.evaluate,
                    evaluation.load_corpus,
                )
            ],
        )
    )


def text_policy_compatible(metadata):
    # Exact current identifiers plus aggregate implementation/rules digest.
    # Deliberately no repair, defaults or upgrade of historical reports.
    from .knowledge_gap_configuration import canonical_json

    return isinstance(metadata, dict) and canonical_json(metadata) == canonical_json(
        policy_metadata()
    )
