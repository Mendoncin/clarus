"""Complete N2 boundary: old marks/snapshots, approvals, formats, scope, privacy."""

from copy import deepcopy
from dataclasses import replace
from datetime import UTC, datetime

import pytest
from apps.conversations import knowledge_gap_domains as domains
from apps.conversations import knowledge_gaps, turns
from apps.conversations.models import KnowledgeGapCaptureEpoch, KnowledgeGapMark
from apps.documents.rag import INSUFFICIENT_CONTEXT_ANSWER, RAGResult
from apps.institutions import analytics, disclosure, monthly
from apps.institutions.models import (
    AnalyticsMonthlyPublication,
    AnalyticsPrivacyRelease,
)
from django.db import connection
from django.test.utils import CaptureQueriesContext

from .analytics_fixtures import institution_history as institution_history
from .knowledge_gap_fixtures import approved_themes as approved_themes_fixture
from .knowledge_gap_fixtures import capture_enabled as capture_enabled_fixture
from .knowledge_gap_fixtures import knowledge_domain as knowledge_domain_fixture
from .test_analytics_v4 import MONTH
from .test_analytics_v4 import enabled as enabled_fixture
from .test_institution_activity_analytics import conversation
from .test_institution_analytics import REPORT_NOW, feedback, metrics
from .test_institution_users_api import institution_env as institution_fixture

institution_env = institution_fixture
enabled = enabled_fixture
knowledge_domain = knowledge_domain_fixture
approved_themes = approved_themes_fixture
capture_enabled = capture_enabled_fixture
pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch):
    monkeypatch.setattr(analytics.timezone, "now", lambda: REPORT_NOW)


def epoch():
    KnowledgeGapCaptureEpoch.objects.update_or_create(
        taxonomy_version=2, defaults={"started_at": datetime(2026, 9, 1, tzinfo=UTC)}
    )


def mark(a, *, version=2, category="deadlines", owner=None):
    return KnowledgeGapMark.objects.create(
        institution=a.institution,
        conversation=conversation(owner or a),
        month=MONTH,
        category=category,
        taxonomy_version=version,
    )


def planted_snapshot(a, *, version=1):
    # Historical migration provenance is represented by its existing tombstone,
    # never reconstructed by the HTTP reader.
    AnalyticsPrivacyRelease.objects.create(
        institution=a.institution, month=MONTH, legacy=True
    )
    payload = monthly.withheld_payload()
    payload["utilization"]["messages"] = {
        "state": "band",
        "code": "100_249",
        "approximate": True,
    }
    payload["knowledge"] = {
        "state": "classified",
        "taxonomy_version": version,
        "coverage": "partial",
        "themes": [
            {
                "category": "deadlines",
                "state": "recurring",
                "count": 999,
                "question": "PRIVATE-N2-OLD-SENTINEL",
            }
        ],
    }
    return AnalyticsMonthlyPublication.objects.create(
        institution=a.institution,
        month=MONTH,
        definitions_version=4,
        policy_version=disclosure.policy_version(),
        payload=payload,
    )


@pytest.mark.parametrize("accept", ["application/json", "text/html"])
def test_gate_masks_existing_snapshot_before_validation_preserving_usage_and_feedback(
    enabled, institution_env, accept
):
    a, _ = institution_env
    row = planted_snapshot(a)
    original = deepcopy(row.payload)
    feedback(a, ["positive"])
    response = a.api.get(
        "/api/institution/analytics/", {"month": "2026-10"}, HTTP_ACCEPT=accept
    )
    assert response.status_code == 200
    data = response.data
    assert data["knowledge"] == monthly.knowledge_state("withheld_by_policy")
    assert data["utilization"]["messages"] == original["utilization"]["messages"]
    assert data["quality"]["feedback"]["positive"] == 1
    rendered = response.render().content.decode()
    for secret in ["deadlines", "Prazos", "PRIVATE-N2-OLD-SENTINEL", '"count": 999']:
        assert secret not in rendered
    row.refresh_from_db()
    assert (
        row.payload == original
    )  # Quarantine at read boundary, no destructive deletion.


def test_old_snapshot_never_bypasses_new_approvals(approved_themes, institution_env):
    a, _ = institution_env
    planted_snapshot(a)
    assert metrics(a.api)["knowledge"] == monthly.knowledge_state("withheld_by_policy")


def test_old_records_are_excluded_even_with_simulated_approvals(
    approved_themes, institution_env
):
    a, _ = institution_env
    for _ in range(20):
        mark(a, version=1)
    assert (
        monthly.protected_knowledge(institution_id=a.institution.pk, month=MONTH)[
            "state"
        ]
        == "not_classified"
    )
    epoch()
    assert (
        monthly.protected_knowledge(institution_id=a.institution.pk, month=MONTH)[
            "themes"
        ]
        == []
    )
    assert KnowledgeGapMark.objects.filter(taxonomy_version=1).count() == 20
    for _ in range(20):
        mark(a, version=2)
    assert monthly.protected_knowledge(institution_id=a.institution.pk, month=MONTH)[
        "themes"
    ] == [{"category": "deadlines", "state": "recurring"}]


def test_two_global_approvals_required_even_in_test_mode(
    enabled, knowledge_domain, monkeypatch
):
    assert not disclosure.authorized("themes")
    monkeypatch.setattr(disclosure, "THEMES_CLASSIFIER_INDEPENDENTLY_VALIDATED", True)
    assert not disclosure.authorized("themes")
    monkeypatch.setattr(disclosure, "THEMES_PRODUCT_PRIVACY_APPROVED", True)
    assert disclosure.authorized("themes")


@pytest.mark.parametrize("missing", ["independent", "product", "date", "domain"])
def test_domain_approval_is_separate_from_classification_and_global_gate(
    approved_themes, institution_env, monkeypatch, missing
):
    a, _ = institution_env
    policy = approved_themes
    if missing == "independent":
        policy = replace(policy, independently_validated=False)
    if missing == "product":
        policy = replace(policy, publication_approved=False)
    if missing == "date":
        policy = replace(policy, approved_from=datetime(2026, 10, 15, tzinfo=UTC))
    monkeypatch.setattr(
        domains, "DOMAIN_POLICIES", () if missing == "domain" else (policy,)
    )
    epoch()
    for _ in range(20):
        mark(a)
    if missing != "domain":
        assert (
            knowledge_gaps.classify(
                "Qual é o prazo para a emissão do cartão da biblioteca?",
                institution_id=a.institution.pk,
                assistant_id=a.assistant.pk,
            )
            == "deadlines"
        )
    result = monthly.protected_knowledge(institution_id=a.institution.pk, month=MONTH)
    assert result["state"] == (
        "not_classified" if missing == "domain" else "withheld_by_policy"
    )
    assert result["themes"] == []


def test_cross_tenant_and_unapproved_assistant_records_never_aggregate(
    approved_themes, institution_env
):
    from apps.assistants.models import Assistant

    a, b = institution_env
    epoch()
    for _ in range(20):
        mark(b)
        from .analytics_db_owner import owner_maintenance

        # Model pre-hardening corrupt history, separately from rejection of new
        # cross-tenant INSERTs in test_f05_review_database.
        with owner_maintenance(trigger="kg_prepared_owner_guard"):
            mark(a, owner=b)
    other = Assistant.objects.create(institution=a.institution, name="Unreviewed")
    for _ in range(20):
        conv = conversation(a, assistant=other)
        KnowledgeGapMark.objects.create(
            institution=a.institution,
            conversation=conv,
            month=MONTH,
            category="deadlines",
            taxonomy_version=2,
        )
    assert (
        monthly.protected_knowledge(institution_id=a.institution.pk, month=MONTH)[
            "themes"
        ]
        == []
    )
    for query in [{"institution_id": b.institution.pk}, {"assistant": other.pk}]:
        assert a.api.get("/api/institution/analytics/", query).status_code == 400
    assert a.api.get("/api/knowledge-gap-marks/").status_code == 404


@pytest.mark.parametrize(
    "query",
    [
        {"themes_enabled": "true"},
        {"approved": "true"},
        {"format": "json"},
        {"download": "csv"},
        {"taxonomy_version": 1},
        {"independently_validated": "true"},
    ],
)
def test_alternate_parameters_cannot_enable_categories(enabled, institution_env, query):
    a, _ = institution_env
    planted_snapshot(a)
    response = a.api.get("/api/institution/analytics/", query)
    assert response.status_code == 400
    assert "deadlines" not in str(response.data) and "PRIVATE" not in str(response.data)


def test_no_category_query_when_publication_is_withheld(enabled, institution_env):
    a, _ = institution_env
    with CaptureQueriesContext(connection) as queries:
        result = metrics(a.api)
    assert result["knowledge"]["state"] == "withheld_by_policy"
    assert all('"conversations_knowledgegapmark"' not in q["sql"] for q in queries)


def test_no_private_text_in_response_or_capture_failure_logs(
    enabled, institution_env, monkeypatch, caplog, capture_enabled
):
    a, _ = institution_env
    conv = conversation(a)
    secret = "PRIVATE-N2-QUESTION-IN-MEMORY"
    monkeypatch.setattr(
        turns,
        "answer_question",
        lambda **kwargs: RAGResult(
            "insufficient_context", INSUFFICIENT_CONTEXT_ANSWER, (), None, None
        ),
    )

    def fail(question, **scope):
        raise ValueError(secret)

    monkeypatch.setattr(knowledge_gaps, "classify", fail)
    turns.ask(user=a.member, conversation_id=conv.pk, question=secret)
    assert secret not in caplog.text
    assert secret not in str(metrics(a.api))
    assert not KnowledgeGapMark.objects.exists()


def test_management_command_cannot_bypass_unvalidated_theme_gate(
    enabled, institution_env, settings
):
    from io import StringIO

    from django.core.management import call_command

    settings.CLARUS_ANALYTICS_ACTIVITY_ENABLED = False
    output = StringIO()
    call_command("analytics_monthly", month="2026-10", stdout=output)
    assert not AnalyticsMonthlyPublication.objects.exists()
    assert "deadlines" not in output.getvalue()
