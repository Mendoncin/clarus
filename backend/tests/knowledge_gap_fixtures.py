"""Synthetic domains for tests only; NEVER imported by application code.

These small examples are tuning/smoke fixtures. The adversarial acceptance
candidate is held in a separate JSON file and is not used to construct rules.
"""

from dataclasses import replace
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
    from .knowledge_gap_coverage_fixtures import ensure_operational_history

    ensure_operational_history(settings, request)
    # Simulate BOTH approvals only to exercise aggregate disclosure controls.
    # This is not an actual independent approval or a production configuration.
    monkeypatch.setattr(disclosure, "THEMES_CLASSIFIER_INDEPENDENTLY_VALIDATED", True)
    monkeypatch.setattr(disclosure, "THEMES_PRODUCT_PRIVACY_APPROVED", True)
    from apps.conversations import knowledge_gap_domains as domains

    policy = replace(
        knowledge_domain,
        independently_validated=True,
        publication_approved=True,
        approved_from=knowledge_domain.effective_from,
    )
    monkeypatch.setattr(domains, "DOMAIN_POLICIES", (policy,))
    return policy


@pytest.fixture
def capture_enabled(settings, request):
    """Explicit server authorization in tests; no publication flags are changed."""
    settings.CLARUS_KNOWLEDGE_CAPTURE_ENABLED = True
    from .knowledge_gap_coverage_fixtures import ensure_operational_history

    ensure_operational_history(settings, request)
