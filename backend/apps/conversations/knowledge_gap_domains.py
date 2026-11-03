"""Operator-reviewed domains for knowledge-gap classification, never tenant input.

There are deliberately NO production profiles. Adding one requires code review,
explicit institutional/Assistant ownership, benign service subjects, category
scope, an effective date and a new classification policy version whenever rules
or subjects change. Category membership alone never authorizes publication.
"""

from dataclasses import dataclass
from datetime import datetime

TAXONOMY_VERSION = 2  # Legacy DB column also versions classifier/domain rules.
CATEGORIES = {
    "service_channels": "Canais de atendimento",
    "required_documents": "Documentação exigida",
    "deadlines": "Prazos",
    "procedures": "Procedimentos",
    "requirements": "Requisitos",
}


@dataclass(frozen=True)
class DomainPolicy:
    institution_id: int
    assistant_id: int
    # Full, explicitly reviewed benign institutional service descriptions. These
    # are positive grammar terminals, never keyword searches or user expressions.
    subjects: tuple[str, ...]
    categories: tuple[str, ...]
    effective_from: datetime
    independently_validated: bool = False
    publication_approved: bool = False
    approved_from: datetime | None = None


DOMAIN_POLICIES: tuple[DomainPolicy, ...] = ()


def institution_policies(institution_id):
    return tuple(p for p in DOMAIN_POLICIES if p.institution_id == institution_id)


def domain_policy(*, institution_id, assistant_id):
    if type(institution_id) is not int or type(assistant_id) is not int:
        return None
    matches = [
        p
        for p in institution_policies(institution_id)
        if p.assistant_id == assistant_id
    ]
    if len(matches) != 1:
        return None
    policy = matches[0]
    if (
        not policy.subjects
        or not policy.categories
        or not set(policy.categories) <= CATEGORIES.keys()
        or len(set(policy.subjects)) != len(policy.subjects)
        or policy.effective_from.tzinfo is None
    ):
        return None
    return policy


def publishable_policies(institution_id, *, start):
    """All configured domains must pass review/coverage; never infer approval
    from a row's stored category, low counts, test success, or taxonomy presence.
    """
    policies = institution_policies(institution_id)
    if not policies or any(
        domain_policy(institution_id=institution_id, assistant_id=p.assistant_id)
        is None
        or not p.independently_validated
        or not p.publication_approved
        or p.approved_from is None
        or p.approved_from.tzinfo is None
        or p.approved_from > start
        or p.effective_from > start
        for p in policies
    ):
        return ()
    return policies
