"""Domain-scoped, closed-language classification. Unknown unless positively supported.

No question copies, external calls, learned categories, personal identifiers or
question fragments are persisted. Closed matching is not a real-world privacy guarantee.
"""

import logging
import re
import unicodedata
from datetime import UTC

from django.db import transaction
from django.utils import timezone

from apps.institutions.models import Institution

# A closed positive language, not a sensitive-word blacklist. An entire question
# must match one reviewed service + one approved intent in a trusted domain.
# Unconsumed personal clauses, negation, mixed intents and near-misses all fail.
from .knowledge_gap_domains import CATEGORIES as CATEGORIES
from .knowledge_gap_domains import TAXONOMY_VERSION, domain_policy
from .knowledge_gap_retention import capture_authorized, mark_deadline
from .models import KnowledgeGapCoverageFailure, KnowledgeGapMark

logger = logging.getLogger(__name__)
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
    text = unicodedata.normalize("NFKD", text.casefold())
    # Strip only ordinary Portuguese accent marks. Dropping ALL combining
    # characters can silently erase combining letters / hidden contextual data.
    text = "".join(
        ch for ch in text if ch not in "\u0300\u0301\u0302\u0303\u0308\u0327"
    )
    return re.sub(r"\s+", " ", text).strip()


def classify(question, *, institution_id=None, assistant_id=None):
    """Only closed, unambiguous general service questions may be categorized.

    No domain, generic vocabulary, personal clauses, unknown synonyms, uncertain
    context or more than one meaning => unknown. We deliberately accept false
    negatives. A category here is NOT permission to aggregate or publish it.
    """
    policy = domain_policy(institution_id=institution_id, assistant_id=assistant_id)
    if policy is None or not isinstance(question, str) or len(question) > 500:
        return "unknown"
    if any(unicodedata.category(ch).startswith("C") for ch in question):
        return "unknown"
    text = normalize(question)
    # Only one optional terminal question mark/period; do not remove contextual
    # clauses, quotes, identifiers, negation or allegedly sensitive words.
    if text.endswith(("?", ".")):
        text = text[:-1].rstrip()
    matches = {
        category
        for category in policy.categories
        for prefix in INTENTS[category]
        for subject in policy.subjects
        if text == prefix + " " + normalize(subject)
    }
    return next(iter(matches)) if len(matches) == 1 else "unknown"


def capture(*, conversation, question, response):
    """Called with THIS turn's in-memory question and persisted response.

    A savepoint isolates classification/storage failures within the response
    transaction. A coverage failure blocks publication when recording is possible.
    Never log an exception that could embed SQL/text from a private question.
    """
    month = response.created_at.astimezone(UTC).date().replace(day=1)
    scope = {
        "institution_id": conversation.institution_id,
        "month": month,
        "taxonomy_version": TAXONOMY_VERSION,
    }
    try:
        with transaction.atomic():
            # Same parent lock/order as publication and cleanup. No late writer
            # can recreate expired marks after cleanup releases this lock.
            Institution.objects.select_for_update().only("pk").get(
                pk=conversation.institution_id
            )
            deadline = mark_deadline(
                institution_id=conversation.institution_id, month=month
            )
            if not capture_authorized() or timezone.now() >= deadline:
                # Configuration/coverage metadata only: no classifier, question,
                # Conversation link or KnowledgeGapMark while capture is blocked.
                # This also prevents an off/on transition hiding a missed turn.
                KnowledgeGapCoverageFailure.objects.get_or_create(**scope)
                return
            category = classify(
                question,
                institution_id=conversation.institution_id,
                assistant_id=conversation.assistant_id,
            )
            KnowledgeGapMark.objects.get_or_create(
                **scope,
                conversation=conversation,
                category=category,
            )
    except Exception:
        logger.warning("Knowledge gap capture failed; thematic coverage unavailable.")
        try:
            with transaction.atomic():
                KnowledgeGapCoverageFailure.objects.get_or_create(**scope)
        except Exception:
            # A database outage cannot be repaired by this best-effort capture.
            # The code release lock remains closed pending operational validation.
            logger.error("Knowledge gap coverage failure could not be recorded.")
