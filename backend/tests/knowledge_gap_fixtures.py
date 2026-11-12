"""Synthetic domains for tests only; NEVER imported by application code.

These small examples are tuning/smoke fixtures. The adversarial acceptance
candidate is held in a separate JSON file and is not used to construct rules.
"""

from datetime import UTC, datetime

import pytest
from apps.conversations import knowledge_gap_domains as domains
from apps.institutions import disclosure


@pytest.fixture
def knowledge_domain(institution_env, monkeypatch):
    a, _ = institution_env
    policy = domains.DomainPolicy(
        institution_id=a.institution.pk,
        assistant_id=a.assistant.pk,
        subjects=(
            "a emissão do cartão da biblioteca",
            "a renovação do empréstimo de livros",
        ),
        categories=tuple(domains.CATEGORIES),
        effective_from=datetime(2026, 9, 1, tzinfo=UTC),
    )
    monkeypatch.setattr(domains, "DOMAIN_POLICIES", (policy,))
    return policy


@pytest.fixture
def approved_themes(enabled, knowledge_domain, monkeypatch, settings, request):
    # Historical-contract tests posit an independently established safe interval.
    # This synthetic cutoff does not establish ANY production rollout history.
    from apps.institutions import legacy_thematic_policy

    from .knowledge_gap_coverage_fixtures import ensure_operational_history

    monkeypatch.setattr(
        legacy_thematic_policy,
        "VERIFIED_LEGACY_SAFE_BEFORE",
        datetime(2027, 1, 1, tzinfo=UTC),
    )
    # Simulate BOTH approvals only to exercise aggregate disclosure controls.
    # This is not an actual independent approval or a production configuration.
    monkeypatch.setattr(disclosure, "THEMES_CLASSIFIER_INDEPENDENTLY_VALIDATED", True)
    monkeypatch.setattr(disclosure, "THEMES_PRODUCT_PRIVACY_APPROVED", True)
    from apps.conversations import knowledge_gap_domains as domains

    from .f05_fixtures import simulated_approved_policy

    if "approved_category_scope" in request.fixturenames:
        from dataclasses import replace

        knowledge_domain = replace(
            knowledge_domain,
            categories=request.getfixturevalue("approved_category_scope"),
        )
    policy = simulated_approved_policy(knowledge_domain, monkeypatch)
    policies = (policy,)
    if "additional_approved_domain" in request.fixturenames:
        policies += (request.getfixturevalue("additional_approved_domain"),)
    monkeypatch.setattr(domains, "DOMAIN_POLICIES", policies)
    ensure_operational_history(settings, request)
    return policy


@pytest.fixture
def capture_enabled(settings, request):
    """Explicit server authorization in tests; no publication flags are changed."""
    settings.CLARUS_KNOWLEDGE_CAPTURE_ENABLED = True
    # Configure all declared synthetic policies before recording their digest.
    for name in ("knowledge_domain", "approved_themes"):
        if name in request.fixturenames:
            request.getfixturevalue(name)
    from .knowledge_gap_coverage_fixtures import ensure_operational_history

    ensure_operational_history(settings, request)
