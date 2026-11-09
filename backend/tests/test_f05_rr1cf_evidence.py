"""Current-policy authorization boundary; fake metadata never certifies a domain."""

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

import pytest
from apps.conversations import knowledge_gap_domains as domains
from apps.conversations import knowledge_gap_evaluation_text as text
from apps.conversations.knowledge_gap_configuration import digest

from .f05_fixtures import approved_test_policy
from .test_f05_classifier_configuration import configured as configured
from .test_f05_classifier_configuration import institution_env as institution_env


def test_policy():
    # Helper is not a pytest test; marked below to avoid collection.
    return domains.DomainPolicy(
        999001,
        999002,
        ("a emissão de certidão municipal",),
        tuple(domains.CATEGORIES),
        datetime(2026, 9, 1, tzinfo=UTC),
    )


test_policy.__test__ = False


def altered(policy, mutation):
    report = json.loads(policy.evidence_json)
    mutation(report)
    return replace(
        policy, evidence_json=json.dumps(report), evidence_digest=digest(report)
    )


def test_T_F01_matching_current_policy_and_human_structure_do_not_authorize():
    p = approved_test_policy(test_policy())
    assert not domains.evidence_valid(p)
    assert (
        json.loads(p.evidence_json)["evaluation_text_policy"] == text.policy_metadata()
    )
    assert not domains.evidence_valid(test_policy())


@pytest.mark.parametrize(
    "defect",
    [
        "missing_metadata",
        "missing_version",
        "old_version",
        "mapping",
        "normalization",
        "effective",
        "presentation",
        "diversity",
        "rules_digest",
        "unicode",
        "report_version",
        "corpus_schema",
        "synthetic",
        "attestation",
        "diversity_attestation",
        "same_reviewers",
        "classifier",
        "domain",
        "not_all_gates",
        "not_eligible",
    ],
)
def test_each_incompatible_field_and_original_stub_are_non_authorizing(defect):
    p = approved_test_policy(test_policy())
    assert not domains.evidence_valid(p)
    before = p.evidence_json

    def mutate(report):
        meta = report["evaluation_text_policy"]
        changes = {
            "old_version": ("policy_version", "pt-evaluation-v3"),
            "mapping": ("mapping_sha256", "0" * 64),
            "normalization": ("normalization_policy", "obsolete-nfkd"),
            "effective": ("classifier_effective_policy", "none"),
            "presentation": ("presentation_policy", "nineteen-tolerated"),
            "diversity": ("diversity_policy", "six-token-exemption"),
            "rules_digest": ("rules_digest", "0" * 64),
            "unicode": ("unicode_version", "16.0.0"),
        }
        if defect in changes:
            k, v = changes[defect]
            meta[k] = v
        elif defect == "missing_metadata":
            report.pop("evaluation_text_policy")
        elif defect == "missing_version":
            meta.pop("policy_version")
        elif defect == "report_version":
            report["report_version"] = 0
        elif defect == "corpus_schema":
            report["corpus_schema_version"] = 0
        elif defect == "synthetic":
            report["corpus_kind"] = "synthetic_development"
        elif defect == "attestation":
            report["human_review"]["independence_attestation"] = None
        elif defect == "diversity_attestation":
            report["human_review"]["diversity_review_reference"] = None
        elif defect == "same_reviewers":
            report["human_review"]["reviewer_b"] = report["human_review"]["reviewer_a"]
        elif defect == "classifier":
            report["classifier_digest"] = "0" * 64
        elif defect == "domain":
            report["policy_digest"] = "0" * 64
        elif defect == "not_all_gates":
            report["all_required_gates_pass"] = False
        else:
            report["final_certification_eligibility"] = False

    candidate = altered(p, mutate)
    assert not domains.evidence_valid(candidate)
    assert p.evidence_json == before
    # Content hashing survives author-controlled edits. It authenticates neither
    # the original stub nor the altered one. Metadata compatibility is separate.
    assert digest(json.loads(candidate.evidence_json)) == candidate.evidence_digest
    if defect in {
        "old_version",
        "mapping",
        "normalization",
        "effective",
        "presentation",
        "diversity",
        "rules_digest",
        "unicode",
    }:
        assert not text.text_policy_compatible(
            json.loads(candidate.evidence_json)["evaluation_text_policy"]
        )
    assert candidate.validated_classifier_digest == p.validated_classifier_digest
    assert candidate.validated_policy_digest == p.validated_policy_digest


def test_historical_report_is_preserved_without_upgrade(tmp_path):
    p = approved_test_policy(test_policy())
    old = altered(
        p,
        lambda r: r.update(
            evaluation_text_policy={
                "policy_version": "pt-evaluation-v3",
                "mapping_sha256": text.MAPPING_DIGEST,
            }
        ),
    )
    path = tmp_path / "historical.json"
    path.write_text(old.evidence_json, encoding="utf-8")
    before = path.read_bytes()
    assert not domains.evidence_valid(old)
    assert path.read_bytes() == before
    assert old.evidence_json == before.decode("utf-8")


def test_implementation_change_invalidates_evidence_without_version_change(monkeypatch):
    p = approved_test_policy(test_policy())
    old = json.loads(p.evidence_json)["evaluation_text_policy"]
    assert not domains.evidence_valid(p)
    monkeypatch.setattr(text, "MAX_DIVERSITY_TOKENS", text.MAX_DIVERSITY_TOKENS - 1)
    current = text.policy_metadata()
    assert old["policy_version"] == current["policy_version"]
    assert old["rules_digest"] != current["rules_digest"]
    assert not text.text_policy_compatible(old)
    assert not domains.evidence_valid(p)


def test_actual_validator_code_is_in_rules_digest(monkeypatch):
    p = approved_test_policy(test_policy())
    metadata = json.loads(p.evidence_json)["evaluation_text_policy"]
    old = metadata["rules_digest"]

    def changed(*args, **kwargs):
        raise ValueError("modified preflight")

    monkeypatch.setattr(text, "diversity_preflight", changed)
    assert text.policy_metadata()["rules_digest"] != old
    assert not text.text_policy_compatible(metadata)
    assert not domains.evidence_valid(p)


def test_unavailable_unicode_validation_cannot_authorize_evidence(
    monkeypatch, tmp_path
):
    p = approved_test_policy(test_policy())
    monkeypatch.setattr(text, "MAPPING_PATH", tmp_path / "missing.json")
    assert not domains.evidence_valid(p)


@pytest.mark.django_db
def test_incompatible_evidence_blocks_capture_and_publication(
    configured, monkeypatch, settings
):
    from apps.conversations import knowledge_gaps as rules
    from apps.conversations.knowledge_gap_configuration import capture_digest
    from apps.conversations.knowledge_gap_coverage import (
        capture_configured,
        current_interval,
        matches_runtime,
        record_transition,
        runtime_configuration,
    )
    from apps.conversations.models import (
        Conversation,
        KnowledgeGapCaptureEpoch,
        KnowledgeGapMark,
        Message,
    )
    from django.utils import timezone

    tenant, policy = configured
    p = approved_test_policy(policy)
    monkeypatch.setattr(domains, "DOMAIN_POLICIES", (p,))
    now = datetime(2027, 1, 2, tzinfo=UTC)
    monkeypatch.setattr(timezone, "now", lambda: now)
    settings.CLARUS_KNOWLEDGE_CAPTURE_ENABLED = True
    settings.CLARUS_KNOWLEDGE_CAPTURE_REVISION = "rr1cf-isolated-test"
    record_transition(workers_quiesced=True)
    # Even the current nine-field success stub is no longer sufficient.
    assert not capture_configured(event_at=now, now=now)
    assert not domains.publishable_policies(tenant.institution.pk, start=now)
    stale = altered(
        p,
        lambda r: r["evaluation_text_policy"].update(policy_version="pt-evaluation-v3"),
    )
    monkeypatch.setattr(domains, "DOMAIN_POLICIES", (stale,))
    assert not domains.evidence_valid(stale)
    assert not domains.capture_evidence_compatible()
    assert isinstance(capture_digest(), str)
    # Invalid/revoked operational configurations remain recordable. Even a
    # fresh matching interval must not authorize incompatible evidence.
    now += timedelta(seconds=1)
    recorded = record_transition(workers_quiesced=True, certify_previous=True)
    assert all(getattr(recorded, k) == v for k, v in runtime_configuration().items())
    assert not matches_runtime(recorded)
    assert current_interval(now=now) is None
    assert not capture_configured(event_at=now, now=now)
    assert not domains.publishable_policies(tenant.institution.pk, start=now)
    epoch, _ = KnowledgeGapCaptureEpoch.objects.get_or_create(
        taxonomy_version=domains.TAXONOMY_VERSION, defaults={"started_at": now}
    )
    assert epoch.started_at <= now
    conv = Conversation.objects.create(
        institution=tenant.institution, assistant=tenant.assistant, user=tenant.admin
    )
    response = Message.objects.create(
        conversation=conv, role="assistant", content="Synthetic fallback"
    )
    guard = Mock(side_effect=AssertionError("obsolete evidence reached classifier"))
    monkeypatch.setattr(rules, "classify", guard)
    configured_spy = Mock(wraps=capture_configured)
    monkeypatch.setattr(rules, "capture_configured", configured_spy)
    rules.capture(
        conversation=conv,
        question="Qual é o prazo para " + policy.subjects[0] + "?",
        response=response,
    )
    configured_spy.assert_called_once()
    guard.assert_not_called()
    assert not KnowledgeGapMark.objects.exists()
    from apps.institutions import cohort_reporting, disclosure

    assert disclosure.THEMES_RELEASE_APPROVED is False
    assert cohort_reporting.THEMATIC_COHORT_COVERAGE_APPROVED is False


def test_current_policy_helpers_do_not_activate_any_gate():
    from apps.institutions import cohort_reporting, disclosure
    from django.conf import settings

    assert domains.DOMAIN_POLICIES == ()
    assert not disclosure.THEMES_RELEASE_APPROVED
    assert not disclosure.THEMES_CLASSIFIER_INDEPENDENTLY_VALIDATED
    assert not cohort_reporting.COHORT_RELEASE_APPROVED
    assert not cohort_reporting.THEMATIC_COHORT_COVERAGE_APPROVED
    assert not settings.CLARUS_KNOWLEDGE_CAPTURE_ENABLED
    assert settings.CLARUS_ANALYTICS_PRIVACY_PROFILE is None


def test_rules_digest_deterministic_across_hash_seeds():
    import os
    import subprocess
    import sys
    from pathlib import Path

    outputs = []
    for seed in (1, 37):
        env = dict(
            os.environ,
            PYTHONPATH=str(Path(__file__).resolve().parents[1]),
            DJANGO_SETTINGS_MODULE="config.settings.test",
            PYTHONHASHSEED=str(seed),
            OPENAI_API_KEY="",
            DB_NAME="offline_unused",
            DB_USER="unused",
            DB_PASSWORD="",
            DB_HOST="127.0.0.1",
            DB_PORT="1",
        )
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                'import django; django.setup(); from apps.conversations.knowledge_gap_evaluation_text import policy_metadata; print(policy_metadata()["rules_digest"])',
            ],
            env=env,
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        )
        outputs.append(result.stdout.strip())
    assert outputs[0] == outputs[1] == text.policy_metadata()["rules_digest"]
