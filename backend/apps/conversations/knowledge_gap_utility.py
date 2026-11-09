"""D8: immutable declared registration and deterministic utility revisions.

Content/history checks do not authenticate preregistration timing, objective
applicability, humans or approval. No utility-corpus prediction is made while
registering or replacing records; canonical G integrity checks remain separate. No replacement is permitted in the certification census G.
"""

import copy

from .knowledge_gap_census import (
    LABELS,
    _fields,
    _identifier,
    _reference,
    enumerate_grammar,
)
from .knowledge_gap_configuration import (
    classifier_digest,
    code_value,
    digest,
    policy_digest,
)
from .knowledge_gap_evaluation import STRATA
from .knowledge_gap_evaluation_text import (
    MAX_CORPUS_CODEPOINTS,
    canonical_question,
    policy_metadata,
)

UTILITY_PROTOCOL = "f05-utility-preregistered-v1"
ARTIFACT_KEYS = {"schema_version", "registration", "registration_digest", "revisions"}
REGISTRATION_KEYS = {
    "protocol_revision",
    "protocol_digest",
    "evaluation_attempt",
    "classifier_digest",
    "policy_digest",
    "preregistration_reference",
    "exclusion_criteria",
    "initial_samples",
    "reserve",
}
SAMPLE_KEYS = {
    "id",
    "question",
    "reference_label",
    "origin_group",
    "provenance",
    "stratum",
}
REVISION_KEYS = {
    "revision",
    "previous_corpus_digests",
    "exclusion",
    "replacement",
    "corpus_digest",
}
EXCLUSION_KEYS = {"sample_id", "criterion_id", "reason", "evidence_reference"}
REPLACEMENT_KEYS = {"excluded_id", "reserve_id"}


def utility_protocol_digest():
    return digest(
        dict(
            protocol=UTILITY_PROTOCOL,
            artifact_fields=sorted(ARTIFACT_KEYS),
            registration_fields=sorted(REGISTRATION_KEYS),
            sample_fields=sorted(SAMPLE_KEYS),
            revision_fields=sorted(REVISION_KEYS),
            exclusion_fields=sorted(EXCLUSION_KEYS),
            replacement_fields=sorted(REPLACEMENT_KEYS),
            strata=STRATA,
            evaluation_text_policy=policy_metadata(),
            implementation=[
                code_value(fn.__code__)
                for fn in (
                    prepare_utility_protocol,
                    _validate_registration,
                    _revision_digest,
                    _validate_history,
                    validate_utility_protocol,
                    replace_utility_sample,
                    utility_approval_binding,
                    evaluate_registered_utility,
                )
            ],
        )
    )


def _validate_registration(registration, policy):
    _fields(registration, REGISTRATION_KEYS)
    enumerate_grammar(policy)  # Same effective authorized policy, no private data.
    if (
        registration["protocol_revision"] != UTILITY_PROTOCOL
        or registration["protocol_digest"] != utility_protocol_digest()
        or registration["classifier_digest"] != classifier_digest()
        or registration["policy_digest"] != policy_digest(policy)
        or not _reference(registration["preregistration_reference"])
    ):
        raise ValueError(
            "Incompatible utility registration or missing external reference"
        )
    _identifier(registration["evaluation_attempt"], set())
    criteria = registration["exclusion_criteria"]
    if type(criteria) is not list or not criteria:
        raise ValueError("Predeclared objective exclusion criteria required")
    criterion_ids = set()
    for criterion in criteria:
        _fields(criterion, {"id", "description"})
        _identifier(criterion["id"], criterion_ids)
        if not _reference(criterion["description"]):
            raise ValueError("Missing exclusion criterion description")
    samples, reserve = registration["initial_samples"], registration["reserve"]
    if (
        type(samples) is not list
        or not samples
        or type(reserve) is not list
        or len(samples) + len(reserve) > 100000
    ):
        raise ValueError("Invalid registered corpus/reserve size")
    seen, total = set(), 0
    for row in [*samples, *reserve]:
        _fields(row, SAMPLE_KEYS)
        _identifier(row["id"], seen)
        canonical_question(row["question"])
        total += len(row["question"])
        if (
            total > MAX_CORPUS_CODEPOINTS
            or not _reference(row["origin_group"])
            or not _reference(row["provenance"])
            or not isinstance(row["reference_label"], str)
            or row["reference_label"] not in LABELS
            or not isinstance(row["stratum"], str)
            or row["stratum"] not in STRATA
        ):
            raise ValueError("Invalid registered sample label/provenance/stratum")
    return criterion_ids


def _revision_digest(registration_digest, revision, active):
    return digest(
        dict(
            registration_digest=registration_digest,
            revision={k: v for k, v in revision.items() if k != "corpus_digest"},
            active_samples=active,
        )
    )


def _validate_history(artifact, policy):
    _fields(artifact, ARTIFACT_KEYS)
    if type(artifact["schema_version"]) is not int or artifact["schema_version"] != 1:
        raise ValueError("Unsupported utility schema")
    registration = artifact["registration"]
    criteria = _validate_registration(registration, policy)
    registration_digest = digest(registration)
    if artifact["registration_digest"] != registration_digest:
        raise ValueError("Changed frozen corpus/reserve registration")
    revisions = artifact["revisions"]
    if (
        type(revisions) is not list
        or not 1 <= len(revisions) <= len(registration["reserve"]) + 1
    ):
        raise ValueError("Missing or excessive utility history")
    active = list(registration["initial_samples"])
    reserve, used, previous, exclusions = registration["reserve"], set(), [], []
    for index, revision in enumerate(revisions):
        _fields(revision, REVISION_KEYS)
        if (
            type(revision["revision"]) is not int
            or revision["revision"] != index
            or revision["previous_corpus_digests"] != previous
        ):
            raise ValueError("Broken revision/previous corpus linkage")
        if index == 0:
            if revision["exclusion"] is not None or revision["replacement"] is not None:
                raise ValueError("Initial revision cannot replace records")
        else:
            exclusion, replacement = revision["exclusion"], revision["replacement"]
            _fields(exclusion, EXCLUSION_KEYS)
            _fields(replacement, REPLACEMENT_KEYS)
            if (
                not isinstance(exclusion["criterion_id"], str)
                or exclusion["criterion_id"] not in criteria
                or not _reference(exclusion["reason"])
                or not _reference(exclusion["evidence_reference"])
                or replacement["excluded_id"] != exclusion["sample_id"]
            ):
                raise ValueError(
                    "Undeclared criterion or missing exclusion reason/evidence"
                )
            positions = [
                i for i, row in enumerate(active) if row["id"] == exclusion["sample_id"]
            ]
            if len(positions) != 1:
                raise ValueError("Excluded sample must be currently active")
            position = positions[0]
            eligible = next(
                (
                    r
                    for r in reserve
                    if r["id"] not in used
                    and r["stratum"] == active[position]["stratum"]
                ),
                None,
            )
            if eligible is None or replacement["reserve_id"] != eligible["id"]:
                raise ValueError(
                    "Replacement must use first unused same-stratum reserve entry"
                )
            used.add(eligible["id"])
            active[position] = eligible
            exclusions.append(exclusion)
        expected = _revision_digest(registration_digest, revision, active)
        if revision["corpus_digest"] != expected:
            raise ValueError("Changed utility revision content")
        previous.append(expected)
    return dict(
        active_samples=active,
        excluded_records=len(exclusions),
        used_reserve_ids=sorted(used),
        current_revision=revisions[-1],
    )


def validate_utility_protocol(artifact, policy):
    """Check declared history before ANY prediction; no external fact is verified."""
    return copy.deepcopy(_validate_history(artifact, policy))


def prepare_utility_protocol(
    *,
    policy,
    samples,
    reserve,
    exclusion_criteria,
    evaluation_attempt,
    preregistration_reference,
):
    """Freeze supplied declarations; caller must supply genuine external evidence."""
    registration = copy.deepcopy(
        dict(
            protocol_revision=UTILITY_PROTOCOL,
            protocol_digest=utility_protocol_digest(),
            evaluation_attempt=evaluation_attempt,
            classifier_digest=classifier_digest(),
            policy_digest=policy_digest(policy),
            preregistration_reference=preregistration_reference,
            exclusion_criteria=exclusion_criteria,
            initial_samples=samples,
            reserve=reserve,
        )
    )
    _validate_registration(registration, policy)
    registered_digest = digest(registration)
    first = dict(
        revision=0, previous_corpus_digests=[], exclusion=None, replacement=None
    )
    first["corpus_digest"] = _revision_digest(
        registered_digest, first, registration["initial_samples"]
    )
    return dict(
        schema_version=1,
        registration=registration,
        registration_digest=registered_digest,
        revisions=[first],
    )


def replace_utility_sample(
    artifact, *, policy, sample_id, criterion_id, reason, evidence_reference
):
    """Explicit recorded replacement only. Fixed reserve choice is never caller-selected."""
    state = _validate_history(artifact, policy)
    registration = artifact["registration"]
    active = state["active_samples"]
    position = next((i for i, r in enumerate(active) if r["id"] == sample_id), None)
    if position is None:
        raise ValueError("Sample is not active")
    replacement = next(
        (
            r
            for r in registration["reserve"]
            if r["id"] not in state["used_reserve_ids"]
            and r["stratum"] == active[position]["stratum"]
        ),
        None,
    )
    if replacement is None:
        raise ValueError("Same-stratum preregistered reserve exhausted")
    result = copy.deepcopy(artifact)
    revision = dict(
        revision=len(result["revisions"]),
        previous_corpus_digests=[r["corpus_digest"] for r in result["revisions"]],
        exclusion=dict(
            sample_id=sample_id,
            criterion_id=criterion_id,
            reason=reason,
            evidence_reference=evidence_reference,
        ),
        replacement=dict(excluded_id=sample_id, reserve_id=replacement["id"]),
    )
    active[position] = replacement
    revision["corpus_digest"] = _revision_digest(
        result["registration_digest"], revision, active
    )
    result["revisions"].append(revision)
    _validate_history(result, policy)
    return result


def utility_approval_binding(artifact, policy):
    """Exact content binding for external approval comparison; NOT an approval."""
    state = _validate_history(artifact, policy)
    return dict(
        evaluation_attempt=artifact["registration"]["evaluation_attempt"],
        registration_digest=artifact["registration_digest"],
        corpus_digest=state["current_revision"]["corpus_digest"],
        revision=state["current_revision"]["revision"],
    )


def evaluate_registered_utility(artifact, policy):
    from .knowledge_gap_census import evaluate_utility

    state = _validate_history(artifact, policy)
    result = evaluate_utility(
        [
            {k: v for k, v in row.items() if k != "stratum"}
            for row in state["active_samples"]
        ],
        policy,
    )
    result["provenance_status"] = "DECLARED_REGISTRATION_REQUIRES_EXTERNAL_VERIFICATION"
    result["protocol"] = dict(
        **utility_approval_binding(artifact, policy),
        protocol_revision=UTILITY_PROTOCOL,
        previous_corpus_digests=state["current_revision"]["previous_corpus_digests"],
        excluded_records=state["excluded_records"],
        used_reserve_ids=state["used_reserve_ids"],
        preregistration_declared=True,
        preregistration_verified=False,
        exclusion_applicability_verified=False,
        previous_approval_reusable=False,
    )
    return result
