"""Canonical public configuration identity; no questions, credentials or marks."""

import hashlib
import json
import sys
import unicodedata
from datetime import UTC
from types import CodeType

CONFIGURATION_VERSION = "f05-config-v1"
RETENTION_PROTOCOL_VERSION = "consuming-cohort-preparation-v1"


def canonical_json(value):
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def digest(value):
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def code_value(value):
    if isinstance(value, CodeType):
        return dict(
            bytecode=value.co_code.hex(),
            names=value.co_names,
            constants=[code_value(x) for x in value.co_consts],
        )
    if isinstance(value, frozenset):
        return dict(
            frozenset=sorted((code_value(x) for x in value), key=canonical_json)
        )
    if isinstance(value, tuple):
        return [code_value(x) for x in value]
    return value


def classifier_manifest():
    from . import knowledge_gaps as rules
    from .knowledge_gap_domains import CATEGORIES, TAXONOMY_VERSION

    implementation = [
        code_value(fn.__code__)
        for fn in (
            rules.CLASSIFIER_ROUTER,
            rules.normalize,
            rules.classifier_text,
            rules.classify_in_policy,
            rules.grammar_candidates,
        )
    ]
    return dict(
        version=CONFIGURATION_VERSION,
        grammar_version=rules.GRAMMAR_VERSION,
        taxonomy_version=TAXONOMY_VERSION,
        categories=CATEGORIES,
        intents={k: sorted(v) for k, v in rules.INTENTS.items()},
        normalization=rules.NORMALIZATION_SPEC,
        unicode_version=unicodedata.unidata_version,
        runtime_code_tag=sys.implementation.cache_tag,
        max_length=rules.MAX_QUESTION_LENGTH,
        terminal_punctuation=list(rules.TERMINAL_PUNCTUATION),
        implementation=implementation,
    )


def classifier_digest():
    return digest(classifier_manifest())


def policy_manifest(policy):
    from .knowledge_gaps import normalize

    return dict(
        version=policy.policy_revision,
        institution_id=policy.institution_id,
        assistant_id=policy.assistant_id,
        subjects=sorted(normalize(s) for s in policy.subjects),
        categories=sorted(policy.categories),
        active=policy.active,
        effective_from=policy.effective_from.astimezone(UTC).isoformat(),
    )


def policy_digest(policy):
    return digest(policy_manifest(policy))


def capture_digest():
    from .knowledge_gap_coverage import matches_runtime
    from .knowledge_gap_domains import (
        DOMAIN_POLICIES,
        capture_evidence_compatible,
        domain_policy,
        evidence_valid,
        policy_evidence_status,
        publishable_policies,
    )
    from .knowledge_gap_evaluation_text import policy_metadata

    policies = [
        dict(
            policy=policy_manifest(p),
            independently_validated=p.independently_validated,
            publication_approved=p.publication_approved,
            approved_from=p.approved_from.astimezone(UTC).isoformat()
            if p.approved_from
            else None,
            evidence_reference=p.evidence_reference,
            approver_reference=p.approver_reference,
            evidence_digest=p.evidence_digest,
            effective_evidence_digest=digest(json.loads(p.evidence_json))
            if p.evidence_json
            else "",
            validated_classifier_digest=p.validated_classifier_digest,
            validated_policy_digest=p.validated_policy_digest,
        )
        for p in DOMAIN_POLICIES
    ]
    return digest(
        dict(
            version=CONFIGURATION_VERSION,
            retention_protocol=RETENTION_PROTOCOL_VERSION,
            authorization_implementation=[
                code_value(fn.__code__)
                for fn in (
                    domain_policy,
                    publishable_policies,
                    evidence_valid,
                    policy_evidence_status,
                    capture_evidence_compatible,
                    matches_runtime,
                )
            ],
            classifier_digest=classifier_digest(),
            evaluation_text_policy=policy_metadata(),
            policies=sorted(policies, key=canonical_json),
        )
    )
