"""Binding F08 acceptance; real writers, PostgreSQL and external protocol v2.

This module MUST NOT install the historical-v4 harness. The runtime prohibition
is exercised with legacy profiles, code approvals and isolated v5 gates enabled.
"""

from datetime import UTC, date, datetime
from io import StringIO
from pathlib import Path
from unittest.mock import Mock

import pytest
from apps.institutions import cohort_reporting, disclosure, monthly, privacy_accounting
from apps.institutions.ledger_integrity import audit_ledger
from apps.institutions.models import (
    AnalyticsCohortRelease,
    AnalyticsCohortSnapshot,
    AnalyticsMonthlyPublication,
    AnalyticsPrivacyRelease,
)
from django.core.management import call_command

from .privacy_fixtures import test_profile as legacy_profile
from .test_cohort_inputs import prepared_inputs as prepared_inputs
from .test_cohort_publication import enabled as enabled
from .test_f07_remediation import authority as authority
from .test_f07_remediation import external_checkpoint as external_checkpoint
from .test_institution_users_api import institution_env as institution_env

pytestmark = pytest.mark.django_db(transaction=True)
MONTH = date(2026, 10, 1)
NOW = datetime(2027, 2, 9, tzinfo=UTC)


def persisted():
    return [
        list(model.objects.order_by("pk").values())
        for model in (
            AnalyticsMonthlyPublication,
            AnalyticsPrivacyRelease,
            AnalyticsCohortRelease,
            AnalyticsCohortSnapshot,
        )
    ]


def external_files(authority):
    return {
        key: Path(authority[key]).read_bytes()
        for key in ("ANCHOR", "JOURNAL", "POSITION")
    }


@pytest.mark.parametrize("path", ["writer", "reservation", "cli", "batch"])
def test_e2e2_v4_cannot_publish_even_with_all_legacy_and_v5_gates(
    institution_env, authority, settings, monkeypatch, path
):
    settings.CLARUS_ANALYTICS_PRIVACY_PROFILE = legacy_profile()
    settings.CLARUS_ANALYTICS_THEMES_ENABLED = True
    for name in (
        "ACTIVITY_RELEASE_APPROVED",
        "THEMES_RELEASE_APPROVED",
        "THEMES_CLASSIFIER_INDEPENDENTLY_VALIDATED",
        "THEMES_PRODUCT_PRIVACY_APPROVED",
    ):
        monkeypatch.setattr(disclosure, name, True)
    monkeypatch.setattr(cohort_reporting, "COHORT_RELEASE_APPROVED", True)
    monkeypatch.setattr(cohort_reporting, "THEMATIC_COHORT_COVERAGE_APPROVED", True)
    assert cohort_reporting.authorized("H")
    before, files = persisted(), external_files(authority)
    if path == "writer":
        assert (
            monthly.publish_month(
                institution_id=institution_env[0].institution.pk, month=MONTH, now=NOW
            )
            is None
        )
    elif path == "reservation":
        assert (
            privacy_accounting.reserve_release(
                institution_id=institution_env[0].institution.pk, month=MONTH
            )
            is None
        )
    else:
        call_command(
            "analytics_monthly",
            **({"month": "2026-10"} if path == "cli" else {}),
            stdout=StringIO(),
        )
    assert persisted() == before
    assert external_files(authority) == files
    assert audit_ledger(check_external=True)["findings"] == {}


def test_v4_refusal_does_not_query_or_sample(
    institution_env, monkeypatch, django_assert_num_queries
):
    from apps.institutions import privacy

    draw = Mock(side_effect=AssertionError("Refused v4 attempt sampled"))
    monkeypatch.setattr(privacy, "discrete_laplace", draw)
    with django_assert_num_queries(0):
        assert (
            monthly.publish_month(
                institution_id=institution_env[0].institution.pk, month=MONTH, now=NOW
            )
            is None
        )
        assert (
            privacy_accounting.reserve_release(
                institution_id=institution_env[0].institution.pk, month=MONTH
            )
            is None
        )
    draw.assert_not_called()


@pytest.fixture
def live_channels(institution_env, authority, settings, monkeypatch):
    """Only provider generation and embeddings replaced; pgvector/RAG stay real."""
    from types import SimpleNamespace

    from apps.assistants.generation import GenerationResult
    from apps.conversations.models import Conversation
    from apps.documents import indexing, rag
    from apps.documents.embeddings import TransientEmbeddingError
    from apps.documents.models import Chunk, Document
    from apps.institutions.cohort_privacy import p2_profile
    from apps.integrations import credentials
    from apps.integrations.models import Integration
    from django.utils import timezone
    from rest_framework.test import APIClient

    settings.CLARUS_ANALYTICS_COHORT_PROFILE = p2_profile().as_dict()
    clock = [datetime(2026, 10, 31, 23, 59, tzinfo=UTC)]
    monkeypatch.setattr(timezone, "now", lambda: clock[0])

    def embeddings(texts):
        assert len(texts) == 1
        if texts[0] == "technical":
            raise TransientEmbeddingError("Test provider unavailable")
        return (
            [[0.0, 1.0] + [0.0] * 1534]
            if texts[0] == "insufficient"
            else [[1.0] + [0.0] * 1535]
        )

    monkeypatch.setattr(indexing, "embed_texts", embeddings)
    monkeypatch.setattr(
        rag,
        "generate_text",
        lambda **kwargs: GenerationResult(
            "Resposta fundamentada de teste", "test-provider", None
        ),
    )
    channels = []
    for tenant in institution_env:
        assistant = tenant.assistant
        assistant.widget_enabled = True
        assistant.save(update_fields=["widget_enabled"])
        doc = Document.objects.create(
            institution=tenant.institution,
            assistant=assistant,
            name="Documento de teste",
            status="ready",
            processed_text="Prazo de quinze dias.",
        )
        Chunk.objects.create(
            institution=tenant.institution,
            document=doc,
            position=0,
            text=doc.processed_text,
            embedding=[1.0] + [0.0] * 1535,
            embedding_model=settings.CLARUS_EMBEDDING_MODEL,
        )
        response = tenant.member_api.post(
            "/api/conversations/", {"assistant": assistant.pk}, format="json"
        )
        assert response.status_code == 201, response.data
        chat = Conversation.objects.get(public_id=response.data["id"])
        assert chat.user == tenant.member
        widget = APIClient()
        response = widget.post(
            f"/api/widget/{assistant.public_id}/sessions/", {}, format="json"
        )
        assert response.status_code == 201, response.data
        widget.credentials(HTTP_AUTHORIZATION=f"Widget {response.data['token']}")
        visitor = Conversation.objects.get(
            assistant=assistant, widget_session__isnull=False
        )
        integration = Integration.objects.create(
            institution=tenant.institution,
            assistant=assistant,
            name="F08 test",
            is_active=True,
        )
        _, secret = credentials.create_credential(integration)
        external = APIClient()
        external.credentials(HTTP_AUTHORIZATION=f"Integration {secret}")
        response = external.post(
            "/api/v2/integration/sessions/",
            {"external_user_id": "f08-test-identity"},
            format="json",
        )
        assert response.status_code == 201, response.data
        external.credentials(
            HTTP_AUTHORIZATION=f"IntegrationSession {response.data['token']}"
        )
        response = external.post(
            "/api/v2/integration/conversations/", {}, format="json"
        )
        assert response.status_code == 201, response.data
        machine = Conversation.objects.get(public_id=response.data["id"])
        assert (
            machine.integration == integration
            and machine.external_user_id == "f08-test-identity"
        )
        assert machine.user_id is None and machine.widget_session_id is None
        assert visitor.user_id is None and visitor.integration_id is None
        assert visitor.widget_session.institution == tenant.institution
        rows = []
        for name, client, conversation, url in (
            (
                "chat",
                tenant.member_api,
                chat,
                f"/api/conversations/{chat.public_id}/messages/",
            ),
            ("widget", widget, visitor, f"/api/widget/{assistant.public_id}/messages/"),
            (
                "integration",
                external,
                machine,
                f"/api/v2/integration/conversations/{machine.public_id}/messages/",
            ),
        ):
            assert conversation.public_id.version == 4
            assert (
                conversation.institution == tenant.institution
                and conversation.assistant == assistant
            )
            rows.append(
                SimpleNamespace(
                    name=name, client=client, conversation=conversation, url=url
                )
            )
        channels.append(rows)
    return clock, channels


def turn(channel, question="normal", *, expected=201):
    from uuid import UUID

    from apps.documents.rag import INSUFFICIENT_CONTEXT_ANSWER

    response = channel.client.post(channel.url, {"content": question}, format="json")
    assert response.status_code == expected, response.data
    if expected == 201:
        assert UUID(response.data["user_message"]["id"]).version == 4
        assert UUID(response.data["assistant_message"]["id"]).version == 4
        assert response.data["status"] == (
            "insufficient_context" if question == "insufficient" else "answered"
        )
        if question == "insufficient":
            assert (
                response.data["assistant_message"]["content"]
                == INSUFFICIENT_CONTEXT_ANSWER
            )
            assert response.data["assistant_message"]["sources"] == []
    return response


def publish_hf(tenant):
    from django.db import transaction

    snapshots = []
    for month in cohort_reporting.quarter_months(MONTH):
        for family in "HF":
            with transaction.atomic(durable=True):
                snapshot = cohort_reporting.publish_family(
                    institution_id=tenant.institution.pk,
                    month=month,
                    family=family,
                    now=NOW,
                )
            assert snapshot is not None
            snapshots.append(snapshot)
    return snapshots


@pytest.mark.parametrize("controlled_h_selection", [False, True])
def test_e2e1_real_three_channels_contributions_publication_api_feedback_idempotency(
    institution_env, authority, live_channels, monkeypatch, controlled_h_selection
):
    from datetime import timedelta
    from types import SimpleNamespace

    from apps.conversations.models import Conversation, Feedback, Message
    from apps.institutions import cohort_accounting, privacy
    from apps.institutions.cohort_contributions import cohort_inputs
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    a, b = institution_env
    clock, channels = live_channels
    first = clock[0]
    a_chat, a_widget, a_external = channels[0]
    b_chat, b_widget, b_external = channels[1]
    for row, questions, question in (
        (a_chat, 1, "normal"),
        (a_widget, 2, "insufficient"),
        (a_external, 5, "normal"),
        (b_chat, 2, "insufficient"),
        (b_widget, 1, "normal"),
        (b_external, 1, "normal"),
    ):
        for _ in range(questions):
            turn(row, question)
        assert row.conversation.messages.filter(role="user").count() == questions
        assert row.conversation.messages.filter(role="assistant").count() == questions
        assert all(m.public_id.version == 4 for m in row.conversation.messages.all())
    response = a.member_api.post(
        "/api/conversations/", {"assistant": a.assistant.pk}, format="json"
    )
    assert response.status_code == 201
    failed = Conversation.objects.get(public_id=response.data["id"])
    turn(
        SimpleNamespace(
            client=a.member_api, url=f"/api/conversations/{failed.public_id}/messages/"
        ),
        "technical",
        expected=503,
    )
    assert list(failed.messages.values_list("role", flat=True)) == ["user"]
    assert failed.user == a.member
    assert Conversation.objects.count() == 7 and Message.objects.count() == 25

    def inputs(tenant):
        return cohort_inputs(
            institution_id=tenant.institution.pk, month=MONTH, observation_days=7
        )

    assert inputs(a) == {"H": [2, 1, 1], "F": [1, 2], "T": [0] * 5}
    assert inputs(b) == {"H": [2, 1, 0], "F": [1, 2], "T": [0] * 5}
    feedback_targets = []
    for rows in channels:
        for i, row in enumerate(rows):
            message = row.conversation.messages.filter(role="assistant").first()
            url = f"{row.url}{message.public_id}/feedback/"
            response = row.client.put(
                url,
                {
                    "rating": "negative" if i == 2 else "positive",
                    "comment": "Comentário exato",
                },
                format="json",
            )
            assert response.status_code == 201, response.data
            feedback_targets.append((row, url))
    assert Feedback.objects.count() == 6
    # Same Conversation outside the exclusive W=7 boundary cannot change its H/F.
    before_inputs = inputs(a)
    assert b_external.client.get(a_external.url).status_code == 404
    assert a_widget.client.get(a_widget.url).status_code == 200
    assert (
        a_widget.client.get(
            f"/api/widget/{b.assistant.public_id}/messages/"
        ).status_code
        == 404
    )
    clock[0] = first + timedelta(days=7)
    turn(a_chat, "insufficient")
    assert inputs(a) == before_inputs
    assert inputs(a)["F"][0] == 1  # The late fallback did not contaminate F.
    assert (
        a.api.get(
            f"/api/conversations/{a_chat.conversation.public_id}/messages/"
        ).status_code
        == 404
    )
    assert b.member_api.get(a_chat.url).status_code == 404
    clock[0] = NOW
    original_rng = privacy.discrete_laplace
    profile = cohort_reporting.configured_profile()
    # Explicit laboratory branch forces independent H selection, while F retains
    # its real RNG. This verifies F interval serialization without depending on
    # a lucky protected H. The native branch uses the real RNG for every cell.
    sampler = Mock(
        side_effect=lambda q: (
            1000 if controlled_h_selection and q == profile.q("H") else original_rng(q)
        )
    )
    monkeypatch.setattr(privacy, "discrete_laplace", sampler)
    base = Path(authority["ANCHOR"]).read_bytes()
    for tenant in institution_env:
        publish_hf(tenant)
    assert sampler.call_count == 30
    assert (
        AnalyticsCohortRelease.objects.count()
        == AnalyticsCohortSnapshot.objects.count()
        == 12
    )
    assert (
        not AnalyticsPrivacyRelease.objects.exists()
        and not AnalyticsMonthlyPublication.objects.exists()
    )
    assert Path(authority["ANCHOR"]).read_bytes() == base
    assert len(Path(authority["JOURNAL"]).read_bytes().splitlines()) == 25
    assert len(Path(authority["POSITION"]).read_bytes().splitlines()) == 25
    assert audit_ledger(check_external=True)["findings"] == {}
    for tenant in institution_env:
        releases = list(
            AnalyticsCohortRelease.objects.filter(institution=tenant.institution)
        )
        for month in cohort_reporting.quarter_months(MONTH):
            assert cohort_accounting.composed_cost(month, releases) == profile.cost(
                "H"
            ) * profile.cost("F")
        with CaptureQueriesContext(connection) as queries:
            response = tenant.api.get(
                "/api/institution/analytics/cohorts/", {"month": "2026-10"}
            )
        assert response.status_code == 200, response.data
        assert not any(
            q["sql"].lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))
            for q in queries
        )
        data = response.data
        assert (
            data["definitions_version"] == 5
            and data["cohort_month"] == "2026-10"
            and data["quarter"] == "2026-Q4"
        )
        volume = data["utilization"]["conversations_started"]
        assert volume["state"] == "interval" and 0 <= volume["lower"] <= volume["upper"]
        assert data["conversation_fallback"]["state"] in {
            "interval",
            "insufficient_protected_evidence",
        }
        if controlled_h_selection:
            interval = data["conversation_fallback"]
            assert (
                interval["state"] == "interval"
                and 0 <= interval["lower_bp"] <= interval["upper_bp"] <= 10000
            )
            assert interval["coverage_scope"] == "conditional_on_publication"
        assert data["feedback"] == {
            "positive": 2,
            "negative": 1,
            "total": 3,
            "positive_rate": 0.6667,
            "negative_rate": 0.3333,
        }
        assert data["knowledge_gaps"]["themes"] == []
        assert (
            not {"messages", "raw_count", "institution_id", "conversation_id"}
            & data.keys()
        )
        assert "Comentário exato" not in str(data) and "f08-test-identity" not in str(
            data
        )
        assert (
            tenant.member_api.get("/api/institution/analytics/cohorts/").status_code
            == 403
        )
    before, files = persisted(), external_files(authority)
    for tenant in institution_env:
        publish_hf(tenant)
    assert (
        persisted() == before
        and external_files(authority) == files
        and sampler.call_count == 30
    )
    # Existing Feedback keeps its creation month even when changed after release.
    row, url = feedback_targets[0]
    assert (
        row.client.put(
            url, {"rating": "negative", "comment": "Revisão exata"}, format="json"
        ).status_code
        == 200
    )
    assert (
        a.api.get("/api/institution/analytics/cohorts/", {"month": "2026-10"}).data[
            "feedback"
        ]["positive"]
        == 1
    )
    assert (
        b.api.get("/api/institution/analytics/cohorts/", {"month": "2026-10"}).data[
            "feedback"
        ]["positive"]
        == 2
    )
    assert a.api.get("/api/feedback/").data["count"] == 3
    assert a.member_api.get("/api/feedback/").status_code == 403
    assert (
        Feedback.objects.filter(
            institution=a.institution, comment="Revisão exata"
        ).count()
        == 1
    )
    assert (
        persisted() == before
        and external_files(authority) == files
        and sampler.call_count == 30
    )


def historical_v4_fixture(tenant, settings):
    """Measured, disclosure-only historical fixture; no runtime writer invoked."""
    from apps.institutions.privacy import privacy_profile

    settings.CLARUS_ANALYTICS_PRIVACY_PROFILE = legacy_profile()
    profile = privacy_profile()
    AnalyticsPrivacyRelease.objects.create(
        institution=tenant.institution,
        month=MONTH,
        legacy=False,
        profile=profile.as_dict(),
        profile_digest=profile.fingerprint,
        charge_ratio=str(profile.release_ratio),
    )
    payload = monthly.withheld_payload()
    payload["utilization"] = {
        "conversations_started": {
            "state": "band",
            "code": "30_99",
            "approximate": True,
        },
        "messages": {"state": "band", "code": "100_249", "approximate": True},
    }
    payload["fallback"] = {
        "state": "interval",
        "lower_percent": 10,
        "upper_percent": 15,
        "upper_inclusive": False,
        "approximate": True,
    }
    return AnalyticsMonthlyPublication.objects.create(
        institution=tenant.institution,
        month=MONTH,
        definitions_version=4,
        policy_version=disclosure.publication_policy_version(),
        payload=payload,
    )


@pytest.mark.parametrize("method", ["get", "head"])
def test_e2e2_history_readonly_unchanged_and_incompatible_v5_stays_blocked(
    institution_env, enabled, settings, monkeypatch, tmp_path, method
):
    from apps.institutions.ledger_integrity import require_publication_integrity
    from django.db import connection
    from django.test.utils import CaptureQueriesContext
    from django.utils import timezone

    from .f07_evidence_fixtures import provision

    a, b = institution_env
    monkeypatch.setattr(timezone, "now", lambda: NOW)
    snapshot = historical_v4_fixture(a, settings)
    # Fixed historical base is provisioned ONCE, before any new attempt.
    authority = provision(tmp_path, settings)
    before, files = persisted(), external_files(authority)
    with CaptureQueriesContext(connection) as queries:
        response = getattr(a.api, method)(
            "/api/institution/analytics/", {"month": "2026-10"}
        )
    assert response.status_code == 200
    assert not any(
        q["sql"].lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))
        for q in queries
    )
    if method == "get":
        assert response.data["definitions_version"] == 4
        assert response.data["publication"]["state"] == "published"
        assert response.data["utilization"] == snapshot.payload["utilization"]
        assert response.data["quality"]["fallback"] == snapshot.payload["fallback"]
        assert (
            b.api.get("/api/institution/analytics/", {"month": "2026-10"}).data[
                "publication"
            ]["state"]
            == "not_published"
        )
    for month in cohort_reporting.quarter_months(MONTH):
        for family in "HF":
            assert (
                cohort_reporting.publish_family(
                    institution_id=a.institution.pk, month=month, family=family, now=NOW
                )
                is None
            )
    assert (
        monthly.publish_month(institution_id=a.institution.pk, month=MONTH, now=NOW)
        is None
    )
    # The lower internal protocol path also cannot create a reservation/intent.
    assert (
        require_publication_integrity(
            institution_id=a.institution.pk,
            month=date(2026, 11, 1),
            profile=monthly.privacy_profile(),
        )
        is None
    )
    assert (
        a.api.get("/api/institution/analytics/cohorts/", {"month": "2026-10"}).data[
            "utilization"
        ]["conversations_started"]["state"]
        == "withheld_by_policy"
    )
    assert persisted() == before and external_files(authority) == files
    assert audit_ledger(check_external=True)["findings"] == {}


def test_e2e3_real_thematic_inputs_never_certify_or_publish(
    institution_env, authority, settings, monkeypatch, prepared_inputs
):
    from types import SimpleNamespace

    from apps.conversations import knowledge_gap_domains as domains
    from apps.conversations.knowledge_gaps import classify_in_policy, grammar_candidates
    from apps.conversations.models import KnowledgeGapMark
    from apps.institutions.cohort_contributions import cohort_inputs
    from django.utils import timezone

    from .test_cohort_inputs import conversation, message

    assert domains.DOMAIN_POLICIES == ()
    assert not cohort_reporting.THEMATIC_COHORT_COVERAGE_APPROVED
    assert not disclosure.THEMES_CLASSIFIER_INDEPENDENTLY_VALIDATED
    assert not disclosure.THEMES_PRODUCT_PRIVACY_APPROVED
    assert not disclosure.THEMES_RELEASE_APPROVED
    # This unregistered, unapproved policy tests the pure grammar, never grants
    # a production domain or a fabricated human certification.
    for i, tenant in enumerate(institution_env):
        policy = domains.DomainPolicy(
            institution_id=tenant.institution.pk,
            assistant_id=tenant.assistant.pk,
            subjects=("emissão de certidão",),
            categories=tuple(domains.CATEGORIES),
            effective_from=datetime(2026, 10, 1, tzinfo=UTC),
        )
        assert not policy.independently_validated and not policy.publication_approved
        assert not domains.evidence_valid(policy)
        candidates = list(grammar_candidates(policy))
        question, category = candidates[i]
        assert classify_in_policy(question, policy) == category
        conv = conversation(tenant)
        message(conv, datetime(2026, 10, 31, tzinfo=UTC))
        message(
            conv, datetime(2026, 10, 31, tzinfo=UTC), role="assistant", fallback=True
        )
        KnowledgeGapMark.objects.create(
            institution=tenant.institution,
            conversation=conv,
            month=MONTH,
            cohort_month=MONTH,
            observation_days=7,
            taxonomy_version=2,
            category=category,
            retention_scope=prepared_inputs[tenant.institution.pk, MONTH, MONTH],
        )
        # An explicit pure-calculation domain proves eligible positive T inputs
        # exist; it is never registered with the real authorization boundary.
        inputs = cohort_inputs(
            institution_id=tenant.institution.pk,
            month=MONTH,
            observation_days=7,
            domains=(
                SimpleNamespace(
                    assistant_id=tenant.assistant.pk, categories=(category,)
                ),
            ),
        )
        assert (
            sum(inputs["T"]) == 60
            and inputs["H"] == [1, 0, 0]
            and inputs["F"] == [1, 0]
        )
    monkeypatch.setattr(timezone, "now", lambda: NOW)
    for tenant in institution_env:
        publish_hf(tenant)
    before, files = persisted(), external_files(authority)
    # Even enabling the thematic setting is insufficient without code approvals,
    # independently reviewed evidence and an approved registered domain.
    settings.CLARUS_ANALYTICS_THEMES_ENABLED = True
    for tenant in institution_env:
        assert not cohort_reporting.authorized("T")
        assert (
            cohort_reporting.publish_family(
                institution_id=tenant.institution.pk, month=MONTH, family="T", now=NOW
            )
            is None
        )
        response = tenant.api.get(
            "/api/institution/analytics/cohorts/", {"month": "2026-10"}
        )
        assert response.status_code == 200
        assert response.data["knowledge_gaps"] == {
            "state": "withheld_by_policy",
            "taxonomy_version": 2,
            "coverage": "partial",
            "themes": [],
        }
    assert domains.DOMAIN_POLICIES == ()
    assert not AnalyticsCohortRelease.objects.filter(family="T").exists()
    assert persisted() == before and external_files(authority) == files
    assert audit_ledger(check_external=True)["findings"] == {}


@pytest.mark.parametrize(
    "query",
    [
        "assistant=1",
        "institution_id=2",
        "month=bad",
        "month=2026-10&month=2026-10",
        "month=2027-02",
    ],
)
def test_canonical_api_invalid_filters_have_no_business_mutation(
    institution_env, authority, monkeypatch, query
):
    from django.utils import timezone

    monkeypatch.setattr(timezone, "now", lambda: NOW)
    before, files = persisted(), external_files(authority)
    assert (
        institution_env[0]
        .api.get("/api/institution/analytics/cohorts/?" + query)
        .status_code
        == 400
    )
    assert persisted() == before and external_files(authority) == files


def test_canonical_api_unauthenticated_and_unavailable(
    institution_env, authority, monkeypatch
):
    from apps.institutions import cohort_api
    from django.db import DatabaseError
    from rest_framework.test import APIClient

    before, files = persisted(), external_files(authority)
    assert APIClient().get("/api/institution/analytics/cohorts/").status_code == 401
    monkeypatch.setattr(
        cohort_api, "report", Mock(side_effect=DatabaseError("private details"))
    )
    response = institution_env[0].api.get("/api/institution/analytics/cohorts/")
    assert response.status_code == 503 and "private details" not in str(response.data)
    assert persisted() == before and external_files(authority) == files


def test_default_gates_and_certification_are_closed(settings):
    from apps.conversations.knowledge_gap_domains import DOMAIN_POLICIES

    for name in (
        "CLARUS_ANALYTICS_ACTIVITY_ENABLED",
        "CLARUS_ANALYTICS_THEMES_ENABLED",
        "CLARUS_ANALYTICS_COHORT_ENABLED",
        "CLARUS_ANALYTICS_ISOLATED_TEST_MODE",
        "CLARUS_KNOWLEDGE_CAPTURE_ENABLED",
    ):
        assert getattr(settings, name) is False
    assert settings.CLARUS_ANALYTICS_COHORT_PROFILE is None
    assert settings.CLARUS_ANALYTICS_PRIVACY_PROFILE is None
    assert settings.CLARUS_ANALYTICS_COHORT_OBSERVATION_DAYS == 7
    assert not cohort_reporting.COHORT_RELEASE_APPROVED
    assert not cohort_reporting.THEMATIC_COHORT_COVERAGE_APPROVED
    assert not disclosure.ACTIVITY_RELEASE_APPROVED
    assert not disclosure.THEMES_RELEASE_APPROVED
    assert not disclosure.THEMES_CLASSIFIER_INDEPENDENTLY_VALIDATED
    assert not disclosure.THEMES_PRODUCT_PRIVACY_APPROVED
    assert DOMAIN_POLICIES == ()


def test_canonical_and_historical_openapi_are_consistent():
    from drf_spectacular.generators import SchemaGenerator
    from drf_spectacular.validation import validate_schema

    schema = SchemaGenerator().get_schema(request=None, public=True)
    validate_schema(schema)
    paths = schema["paths"]
    v4 = paths["/api/institution/analytics/"]["get"]["description"]
    v5 = paths["/api/institution/analytics/cohorts/"]["get"]["description"]
    assert "exclusivamente de leitura histórica" in v4
    assert "permanentemente retiradas" in v4 and "geométrica histórica" in v4
    assert "sem alegação de anonimato ou privacidade diferencial" not in v4
    assert "D-N1(a): canonical" in v5
    for text in (v4, v5):
        assert "Conversation" in text and "Feedback is exact" in text
        assert "No person-level bounding" in text
    assert set(paths["/api/institution/analytics/cohorts/"]) == {"get"}
