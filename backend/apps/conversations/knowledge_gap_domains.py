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
    active: bool = True
    policy_revision: str = "domain-policy-v1"
    evidence_reference: str = ""
    approver_reference: str = ""
    evidence_digest: str = ""
    validated_classifier_digest: str = ""
    validated_policy_digest: str = ""
    # Reviewed report supplied by an internal deployment, never an API field.
    evidence_json: str = ""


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
    from .knowledge_gaps import normalize

    if (
        policy.active is not True
        or not isinstance(policy.policy_revision, str)
        or not policy.policy_revision
        or len(policy.policy_revision) > 64
        or not isinstance(policy.subjects, (list, tuple))
        or not isinstance(policy.categories, (list, tuple))
        or not policy.subjects
        or not policy.categories
        or not set(policy.categories) <= CATEGORIES.keys()
        or any(not isinstance(s, str) or not s.strip() for s in policy.subjects)
        or len({normalize(s) for s in policy.subjects}) != len(policy.subjects)
        or len(set(policy.categories)) != len(policy.categories)
        or not isinstance(policy.effective_from, datetime)
        or policy.effective_from.tzinfo is None
    ):
        return None
    return policy


def publishable_policies(institution_id, *, start):
    """All configured domains must pass review/coverage; never infer approval
    from a row's stored category, low counts, test success, or taxonomy presence.
    """
    from apps.assistants.models import Assistant

    policies = institution_policies(institution_id)
    if not policies or any(
        not Assistant.objects.filter(
            pk=p.assistant_id, institution_id=institution_id, is_active=True
        ).exists()
        or domain_policy(institution_id=institution_id, assistant_id=p.assistant_id)
        is None
        or p.independently_validated is not True
        or p.publication_approved is not True
        or not evidence_valid(p)
        or p.approved_from is None
        or p.approved_from.tzinfo is None
        or p.approved_from > start
        or p.effective_from > start
        for p in policies
    ):
        return ()
    return policies


def policy_evidence_status(policy):
    """Recompute technical evidence; declarations never verify human authority.

    D1–D8 are approved. Actual certification still needs externally verified human
    review and a distinct reviewed institutional authorization action. No trusted
    external attestation/authorization has been supplied or configured here.
    Neither a digest, a commit nor names in a report establish those facts.
    """
    from . import knowledge_gap_census as census
    from .knowledge_gap_configuration import classifier_digest, digest, policy_digest

    status = dict(
        evidence_structure_valid=False,
        technical_census_pass=False,
        attestation_declared=False,
        attestation_verified=False,
        institutional_approval_verified=False,
        certification_status="NOT_CERTIFIED",
    )
    try:
        report = census.load_evidence_json(policy.evidence_json)
        if (
            digest(report) != policy.evidence_digest
            or policy.validated_classifier_digest != classifier_digest()
            or policy.validated_policy_digest != policy_digest(policy)
            or not census.verify_technical_evidence(report, policy)
        ):
            return status
        result = report["technical_evaluation_result"]
        status.update(
            evidence_structure_valid=True,
            technical_census_pass=result["technical_census_result"] == "PASS",
            attestation_declared=result["attestation_declared"],
        )
    except (
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        OverflowError,
        RecursionError,
    ):
        pass
    return status


def evidence_valid(policy):
    """Authorization requires recomputed G success AND verified external approval.

    The latter is deliberately unavailable from author-controlled JSON or policy
    booleans. Valid technical evidence remains prepared but uncertified until a
    separately reviewed external governance integration/action establishes it.
    """
    status = policy_evidence_status(policy)
    return (
        status["technical_census_pass"]
        and status["attestation_verified"]
        and status["institutional_approval_verified"]
    )


def capture_evidence_compatible():
    """Certification claims cannot authorize capture with incompatible evidence.

    Unapproved diagnostic domains retain their existing capture semantics.
    Operational transition recording remains possible after revocation/invalidity.
    """
    return all(
        not (p.independently_validated or p.publication_approved) or evidence_valid(p)
        for p in DOMAIN_POLICIES
    )
