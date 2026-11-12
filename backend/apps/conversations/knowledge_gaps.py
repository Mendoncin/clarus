"""Domain-scoped, closed-language classification. Unknown unless positively supported.

No question copies, external calls, learned categories, personal identifiers or
question fragments are persisted. Closed matching is not a real-world privacy guarantee.
"""

import logging
import re
import unicodedata
from datetime import UTC, timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.institutions.models import Institution

from .knowledge_gap_coverage import capture_configured, coverage_lock

# A closed positive language, not a sensitive-word blacklist. An entire question
# must match one reviewed service + one approved intent in a trusted domain.
# Unconsumed personal clauses, negation, mixed intents and near-misses all fail.
from .knowledge_gap_domains import CATEGORIES as CATEGORIES
from .knowledge_gap_domains import TAXONOMY_VERSION, domain_policy
from .knowledge_gap_retention import mark_deadline
from .models import (
    Conversation,
    KnowledgeGapCaptureEpoch,
    KnowledgeGapCoverageFailure,
    KnowledgeGapMark,
    KnowledgeGapRetentionScope,
    Message,
)

logger = logging.getLogger(__name__)
GRAMMAR_VERSION = "closed-intents-v1"
MAX_QUESTION_LENGTH = 500
TERMINAL_PUNCTUATION = ("?", ".")
NORMALIZATION_SPEC = {
    "version": "nfkd-portuguese-v1",
    "unicode": "NFKD",
    "strip_marks": "\u0300\u0301\u0302\u0303\u0308\u0327",
    "casefold": True,
    "collapse_whitespace": True,
}
INTENTS = {
    "required_documents": (
        "quais documentos sao exigidos para",
        "qual a documentacao necessaria para",
    ),
    "procedures": ("como solicitar", "qual o procedimento para solicitar"),
    "requirements": ("quais sao os requisitos para", "quem pode solicitar"),
    "deadlines": ("qual e o prazo para", "ate quando e possivel solicitar"),
    "service_channels": (
        "qual e o canal de atendimento para",
        "onde obter informacoes institucionais sobre",
    ),
}


def normalize(text):
    text = unicodedata.normalize(
        NORMALIZATION_SPEC["unicode"],
        text.casefold() if NORMALIZATION_SPEC["casefold"] else text,
    )
    # Strip only ordinary Portuguese accent marks. Dropping ALL combining
    # characters can silently erase combining letters / hidden contextual data.
    text = "".join(ch for ch in text if ch not in NORMALIZATION_SPEC["strip_marks"])
    return (
        re.sub(r"\s+", " ", text) if NORMALIZATION_SPEC["collapse_whitespace"] else text
    ).strip()


def classifier_text(question):
    """Exact pure match representation; guards remain in classify_in_policy."""
    text = normalize(question)
    # Only one optional terminal question mark/period; do not remove contextual
    # clauses, quotes, identifiers, negation or allegedly sensitive words.
    if text.endswith(TERMINAL_PUNCTUATION):
        text = text[:-1].rstrip()
    return text


def classify(question, *, institution_id=None, assistant_id=None):
    """Only closed, unambiguous general service questions may be categorized.

    No domain, generic vocabulary, personal clauses, unknown synonyms, uncertain
    context or more than one meaning => unknown. We deliberately accept false
    negatives. A category here is NOT permission to aggregate or publish it.
    """
    policy = domain_policy(institution_id=institution_id, assistant_id=assistant_id)
    return classify_in_policy(question, policy)


def classify_in_policy(question, policy):
    """Closed-match contract: the ONLY positive path is grammar_candidates.

    A positive result implies classifier_text(question) is exactly a candidate
    with one category. Input guards can only remove matches, never add them.
    This is a representation contract, not a claim about contextual meaning.
    """
    if (
        policy is None
        or not isinstance(question, str)
        or len(question) > MAX_QUESTION_LENGTH
    ):
        return "unknown"
    if any(unicodedata.category(ch).startswith("C") for ch in question):
        return "unknown"
    text = classifier_text(question)
    matches = {
        category
        for terminal, category in grammar_candidates(policy)
        if text == terminal
    }
    return next(iter(matches)) if len(matches) == 1 else "unknown"


def grammar_candidates(policy):
    """Single source of positive terminals for runtime and offline enumeration."""
    return (
        (prefix + " " + normalize(subject), category)
        for category in policy.categories
        for prefix in INTENTS[category]
        for subject in policy.subjects
    )


# Loaded router identity; test-only fault injection is not a deployment revision.
CLASSIFIER_ROUTER = classify
CLOSED_CLASSIFIER = classify_in_policy


def _diagnose(scope):
    """Internal only; never changes operational history or public eligibility."""
    try:
        with transaction.atomic():
            Institution.objects.select_for_update().only("pk").get(
                pk=scope["institution_id"]
            )
            coverage_lock()
            KnowledgeGapCoverageFailure.objects.get_or_create(**scope)
    except Exception:
        logger.error("Knowledge gap internal diagnostic could not be recorded.")


def capture(*, conversation, question, response):
    """Contain a failed turn contribution, never invalidate other contributions.

    Parent locks outlive the classifier/storage savepoint. Recovery writes only
    private diagnostics; no unknown/positive mark is recreated after expiry.
    """
    month = response.created_at.astimezone(UTC).date().replace(day=1)
    scope = {
        "institution_id": conversation.institution_id,
        "month": month,
        "taxonomy_version": TAXONOMY_VERSION,
    }
    try:
        with transaction.atomic():
            Institution.objects.select_for_update().only("pk").get(
                pk=conversation.institution_id
            )
            coverage_lock()
            checked_at = timezone.now()
            epoch = KnowledgeGapCaptureEpoch.objects.filter(
                taxonomy_version=TAXONOMY_VERSION
            ).first()
            owned = Conversation.objects.filter(
                pk=conversation.pk,
                institution_id=conversation.institution_id,
                assistant_id=conversation.assistant_id,
                assistant__institution_id=conversation.institution_id,
            ).exists()
            if not owned or response.conversation_id != conversation.pk:
                return
            if epoch is None or response.created_at < epoch.started_at:
                _diagnose(scope)
                return
            if not capture_configured(event_at=response.created_at, now=checked_at):
                _diagnose(scope)
                return
            metadata = cohort_metadata(conversation, response)
            consumer = metadata.get("cohort_month")
            if consumer is None:
                # Outside W / unsupported response: no mark, classifier or NULL
                # retention scope. Historical NULL rows remain cleanup-only.
                return
            from .knowledge_gap_retention import prepared_deadline

            prepared = prepared_deadline(
                institution_id=conversation.institution_id,
                cohort_month=consumer,
                event_month=month,
            )
            if prepared is None or checked_at >= prepared:
                _diagnose(scope)
                return
            if checked_at >= mark_deadline(
                institution_id=conversation.institution_id,
                month=month,
                cohort_month=consumer,
            ):
                _diagnose(scope)
                return
            try:
                with transaction.atomic():
                    category = classify(
                        question,
                        institution_id=conversation.institution_id,
                        assistant_id=conversation.assistant_id,
                    )
                    # A classification may cross the UTC expiry instant. The
                    # parent/global locks remain held; recheck before writing.
                    written_at = timezone.now()
                    if not capture_configured(
                        event_at=response.created_at, now=written_at
                    ) or written_at >= mark_deadline(
                        institution_id=conversation.institution_id,
                        month=month,
                        cohort_month=consumer,
                    ):
                        _diagnose(scope)
                        return
                    if consumer is not None:
                        metadata["retention_scope"] = (
                            KnowledgeGapRetentionScope.objects.get(
                                institution_id=conversation.institution_id,
                                month=month,
                                cohort_month=consumer,
                            )
                        )
                    KnowledgeGapMark.objects.get_or_create(
                        **scope,
                        conversation=conversation,
                        category=category,
                        defaults=metadata,
                    )
            except Exception:
                logger.warning(
                    "Knowledge gap contribution unavailable; internal diagnostic recorded when possible."
                )
                _diagnose(scope)
    except Exception:
        logger.warning(
            "Knowledge gap contribution unavailable; internal diagnostic recorded when possible."
        )
        _diagnose(scope)


def cohort_metadata(conversation, response):
    """No backfill, copies or guessed question/answer pairing.

    The caller supplies the actual persisted response from the original turn.
    Existing marks are never upgraded by get_or_create. Original event-month
    retention is unchanged, including cross-month cohort associations.
    """
    from .classification import insufficient_context_predicate

    days = settings.CLARUS_ANALYTICS_COHORT_OBSERVATION_DAYS
    if type(days) is not int or not 1 <= days <= 32767:
        return {}
    if response.pk is None or response.conversation_id != conversation.pk:
        return {}
    event_at = (
        Message.objects.filter(pk=response.pk, conversation_id=conversation.pk)
        .filter(insufficient_context_predicate())
        .values_list("created_at", flat=True)
        .first()
    )
    if event_at is None:
        return {}
    first = (
        Message.objects.filter(conversation_id=conversation.pk, role=Message.Role.USER)
        .order_by("created_at", "pk")
        .values_list("created_at", flat=True)
        .first()
    )
    if first is None or not first <= event_at < first + timedelta(days=days):
        return {}
    return {
        "cohort_month": first.astimezone(UTC).date().replace(day=1),
        "observation_days": days,
    }
