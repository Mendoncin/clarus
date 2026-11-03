"""Small operator-owned intent taxonomy. Conservative, incomplete lexical rules.

No question copies, external calls, learned categories, personal identifiers or
question fragments are persisted. Exclusion lists cannot detect all sensitivity.
"""

import logging
import re
import unicodedata
from datetime import UTC

from django.db import transaction

from .models import KnowledgeGapCoverageFailure, KnowledgeGapMark

TAXONOMY_VERSION = 1
logger = logging.getLogger(__name__)
CATEGORIES = {
    "service_channels": "Canais de atendimento",
    "required_documents": "Documentação exigida",
    "deadlines": "Prazos",
    "procedures": "Procedimentos",
    "requirements": "Requisitos",
}
RULES = {
    "required_documents": r"\b(documentos? (exigidos?|necessarios?|obrigatorios?)|documentacao (exigida|necessaria|obrigatoria))\b",
    "procedures": r"\b(como (solicitar|requerer|fazer|proceder)|procedimentos?|passo a passo)\b",
    "requirements": r"\b(requisitos?|criterios? de elegibilidade|quem pode (solicitar|participar))\b",
    "deadlines": r"\b(prazos?|data limite|ate quando)\b",
    "service_channels": r"\b(canais? de atendimento|horarios? de atendimento|onde (obter atendimento|entrar em contato)|telefone de atendimento)\b",
}
EXCLUDED = re.compile(
    r"\b(saude|medic\w*|diagnostic\w*|doenca\w*|hiv|aids|cancer|gravidez|"
    r"gestante|aborto|sexual\w*|genero|relig\w*|politic\w*|sindica\w*|rac\w*|"
    r"etnic\w*|deficien\w*|viol\w*|assedio|denuncia|disciplin\w*|demissao|"
    r"salari\w*|renda|divida\w*|beneficio\w*|cpf|rg|passaporte|laudo\w*|"
    r"psicol\w*|psiqu\w*|depress\w*|autis\w*|prisao|criminal\w*|imigr\w*)\b"
)


def classify(question):
    text = unicodedata.normalize("NFKD", question.casefold())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"\s+", " ", text).strip()
    if EXCLUDED.search(text) or re.search(r"\d|@|https?://", text):
        return "unknown"
    # Negation, quotation and long text make lexical intent unreliable.
    if len(text) > 500 or re.search(r"\b(nao|nem|exceto|sem)\b|[\"“”]", text):
        return "unknown"
    matches = [code for code, pattern in RULES.items() if re.search(pattern, text)]
    return matches[0] if len(matches) == 1 else "unknown"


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
            KnowledgeGapMark.objects.get_or_create(
                **scope, conversation=conversation, category=classify(question)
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
