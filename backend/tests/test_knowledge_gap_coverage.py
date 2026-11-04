"""N1 neighboring-world reproduction and regression (synthetic faults only)."""

from copy import deepcopy
from datetime import UTC, date, datetime

import pytest
from apps.conversations import knowledge_gaps, turns
from apps.conversations.models import KnowledgeGapCaptureEpoch, KnowledgeGapMark
from apps.documents.rag import INSUFFICIENT_CONTEXT_ANSWER, RAGResult
from apps.institutions import monthly
from apps.institutions.models import (
    AnalyticsMonthlyPublication,
    AnalyticsPrivacyRelease,
)
from django.db import transaction
from django.utils import timezone

from .knowledge_gap_fixtures import approved_themes as approved_themes_fixture
from .knowledge_gap_fixtures import capture_enabled as capture_enabled_fixture
from .knowledge_gap_fixtures import knowledge_domain as knowledge_domain_fixture
from .test_analytics_v4 import enabled as enabled_fixture
from .test_institution_activity_analytics import conversation, message
from .test_institution_analytics import REPORT_NOW, metrics
from .test_institution_users_api import institution_env as institution_fixture

institution_env = institution_fixture
enabled = enabled_fixture
knowledge_domain = knowledge_domain_fixture
approved_themes = approved_themes_fixture
capture_enabled = capture_enabled_fixture
pytestmark = pytest.mark.django_db
MONTH = date(2026, 10, 1)
TURN_AT = datetime(2026, 10, 10, tzinfo=UTC)
QUESTION = "Qual é o prazo para a emissão do cartão da biblioteca?"
FAULT = "SYNTHETIC_CLASSIFIER_FAULT"


def neighboring_worlds(
    a, monkeypatch, failures, *, failure_kind="classification", base_assistant=None
):
    """Same classifier/fault rule, clock, tenant, base data and unspent ledger.

    Only the additional complete failed Conversations differ. Worlds roll back
    in this disposable test DB; no live ledger is ever reset.
    """
    original = knowledge_gaps.classify

    def classifier(question, **scope):
        if question == FAULT:
            if failure_kind == "storage":
                return "unknown"
            raise RuntimeError("Synthetic private classification error")
        return original(question, **scope)

    monkeypatch.setattr(knowledge_gaps, "classify", classifier)
    if failure_kind == "storage":
        original_save = KnowledgeGapMark.objects.get_or_create

        def store(**kwargs):
            if kwargs["category"] == "unknown":
                from django.db import OperationalError

                raise OperationalError("Synthetic private storage error")
            return original_save(**kwargs)

        monkeypatch.setattr(KnowledgeGapMark.objects, "get_or_create", store)
    elif failure_kind == "diagnostic":
        from apps.conversations.models import KnowledgeGapCoverageFailure

        def diagnostic(**kwargs):
            raise RuntimeError("Synthetic private diagnostic error")

        monkeypatch.setattr(
            KnowledgeGapCoverageFailure.objects, "get_or_create", diagnostic
        )
    monkeypatch.setattr(
        turns,
        "answer_question",
        lambda **kwargs: RAGResult(
            "insufficient_context", INSUFFICIENT_CONTEXT_ANSWER, (), None, None
        ),
    )
    KnowledgeGapCaptureEpoch.objects.update_or_create(
        taxonomy_version=2, defaults={"started_at": datetime(2026, 9, 1, tzinfo=UTC)}
    )
    monkeypatch.setattr(timezone, "now", lambda: TURN_AT)
    for _ in range(20):
        conv = conversation(a, assistant=base_assistant)
        turns.ask(user=a.member, conversation_id=conv.pk, question=QUESTION)
    base = list(KnowledgeGapMark.objects.order_by("pk").values())
    from apps.conversations.models import KnowledgeGapCaptureInterval

    operational = list(KnowledgeGapCaptureInterval.objects.order_by("pk").values())
    worlds = []
    for extra in [0, failures]:
        with transaction.atomic():
            monkeypatch.setattr(timezone, "now", lambda: TURN_AT)
            for _ in range(extra):
                conv = conversation(a)
                turns.ask(user=a.member, conversation_id=conv.pk, question=FAULT)
            assert list(KnowledgeGapMark.objects.order_by("pk").values()) == base
            assert (
                list(KnowledgeGapCaptureInterval.objects.order_by("pk").values())
                == operational
            )
            assert not AnalyticsMonthlyPublication.objects.exists()
            assert not AnalyticsPrivacyRelease.objects.exists()
            monkeypatch.setattr(timezone, "now", lambda: REPORT_NOW)
            response = a.api.get("/api/institution/analytics/", {"month": "2026-10"})
            assert response.status_code == 200
            worlds.append((deepcopy(response.json()), dict(response.items())))
            transaction.set_rollback(True)
    return worlds


def test_n1_a_failed_contribution_has_identical_thematic_joint_output(
    institution_env, approved_themes, capture_enabled, monkeypatch
):
    a, _ = institution_env
    (left, left_headers), (right, right_headers) = neighboring_worlds(a, monkeypatch, 1)
    assert left == right  # Chosen base keeps the protected activity bands equal.
    assert left_headers == right_headers
    assert left["knowledge"]["state"] == "classified"
    assert left["knowledge"] == right["knowledge"]
    assert left["month"] == right["month"]
    assert left["available_months"] == right["available_months"]
    assert left["publication"] == right["publication"]
    assert left["policy_version"] == right["policy_version"]


@pytest.mark.parametrize("failures", [2, 20])
def test_n1_b_multiple_failed_contributions_leave_valid_theme_inputs_intact(
    institution_env, approved_themes, capture_enabled, monkeypatch, failures
):
    a, _ = institution_env
    (left, _), (right, _) = neighboring_worlds(a, monkeypatch, failures)
    assert left["knowledge"] == right["knowledge"]
    assert left["publication"] == right["publication"]


@pytest.mark.parametrize("failure_kind", ["storage", "diagnostic"])
def test_n1_k_storage_and_diagnostic_errors_add_no_public_error_indicator(
    institution_env, approved_themes, capture_enabled, monkeypatch, failure_kind, caplog
):
    a, _ = institution_env
    (left, headers), (right, other_headers) = neighboring_worlds(
        a, monkeypatch, 1, failure_kind=failure_kind
    )
    assert left == right and headers == other_headers
    assert "Synthetic private" not in caplog.text
    assert FAULT not in str(right)
    assert right["knowledge"]["coverage"] == "partial"


def test_n1_j_failure_does_not_discard_other_assistant_contributions(
    institution_env, approved_themes, capture_enabled, monkeypatch
):
    from dataclasses import replace

    from apps.assistants.models import Assistant
    from apps.conversations import knowledge_gap_domains

    a, _ = institution_env
    assistant = Assistant.objects.create(
        institution=a.institution, name="Synthetic second domain"
    )
    domain = replace(approved_themes, assistant_id=assistant.pk)
    monkeypatch.setattr(
        knowledge_gap_domains, "DOMAIN_POLICIES", (approved_themes, domain)
    )
    (left, _), (right, _) = neighboring_worlds(
        a, monkeypatch, 1, base_assistant=assistant
    )
    assert left["knowledge"] == right["knowledge"]
    assert right["knowledge"]["state"] == "classified"
    assert (
        a.api.get(
            "/api/institution/analytics/", {"assistant": assistant.pk}
        ).status_code
        == 400
    )


def test_n1_h_late_diagnostics_do_not_change_snapshot_or_spend_again(
    institution_env, approved_themes, capture_enabled, monkeypatch
):
    from apps.conversations.models import KnowledgeGapCoverageFailure
    from apps.institutions import privacy

    a, _ = institution_env
    KnowledgeGapCaptureEpoch.objects.update_or_create(
        taxonomy_version=2, defaults={"started_at": datetime(2026, 9, 1, tzinfo=UTC)}
    )
    monkeypatch.setattr(timezone, "now", lambda: REPORT_NOW)
    before = metrics(a.api, month="2026-10")
    snapshot = AnalyticsMonthlyPublication.objects.get()
    release = AnalyticsPrivacyRelease.objects.get()
    payload = deepcopy(snapshot.payload)
    KnowledgeGapCoverageFailure.objects.create(
        institution=a.institution, month=MONTH, taxonomy_version=2
    )
    monkeypatch.setattr(
        privacy,
        "discrete_laplace",
        lambda q: pytest.fail("Late failure resampled a spent month"),
    )
    assert metrics(a.api, month="2026-10") == before
    snapshot.refresh_from_db()
    assert (
        snapshot.payload == payload
        and AnalyticsPrivacyRelease.objects.get().pk == release.pk
    )


def test_n1_i_other_tenant_failure_does_not_change_report_or_budget(
    institution_env, approved_themes, capture_enabled, monkeypatch
):
    from dataclasses import replace

    from apps.conversations import knowledge_gap_domains

    a, b = institution_env
    domain_b = replace(
        approved_themes, institution_id=b.institution.pk, assistant_id=b.assistant.pk
    )
    monkeypatch.setattr(
        knowledge_gap_domains, "DOMAIN_POLICIES", (approved_themes, domain_b)
    )
    KnowledgeGapCaptureEpoch.objects.update_or_create(
        taxonomy_version=2, defaults={"started_at": datetime(2026, 9, 1, tzinfo=UTC)}
    )
    monkeypatch.setattr(timezone, "now", lambda: REPORT_NOW)
    before = metrics(b.api, month="2026-10")
    budget = list(AnalyticsPrivacyRelease.objects.values())
    response = message(conversation(a), "assistant")
    response.refresh_from_db()

    def fail(*args, **kwargs):
        raise RuntimeError("Synthetic fault")

    monkeypatch.setattr(knowledge_gaps, "classify", fail)
    knowledge_gaps.capture(
        conversation=response.conversation, question=FAULT, response=response
    )
    assert metrics(b.api, month="2026-10") == before
    assert list(AnalyticsPrivacyRelease.objects.values()) == budget
    assert not AnalyticsMonthlyPublication.objects.filter(
        institution=a.institution
    ).exists()


def test_expiry_during_classification_cannot_create_a_late_mark(
    institution_env, capture_enabled, knowledge_domain, monkeypatch
):
    from datetime import timedelta

    a, _ = institution_env
    response = message(conversation(a), "assistant")
    response.refresh_from_db()
    expiry = datetime(2026, 12, 16, tzinfo=UTC)
    monkeypatch.setattr(timezone, "now", lambda: expiry - timedelta(microseconds=1))

    def classify(*args, **kwargs):
        monkeypatch.setattr(timezone, "now", lambda: expiry)
        return "deadlines"

    monkeypatch.setattr(knowledge_gaps, "classify", classify)
    knowledge_gaps.capture(
        conversation=response.conversation, question=QUESTION, response=response
    )
    assert not KnowledgeGapMark.objects.exists()


def test_n1_l_enabled_history_never_bypasses_publication_gates(
    institution_env, capture_enabled, monkeypatch
):
    from io import StringIO

    from apps.institutions import disclosure
    from django.core.management import call_command

    a, _ = institution_env
    monkeypatch.setattr(timezone, "now", lambda: REPORT_NOW)
    assert not disclosure.authorized("themes")
    result = metrics(a.api, month="2026-10")
    assert result["knowledge"]["state"] == "withheld_by_policy"
    call_command("analytics_monthly", month="2026-10", stdout=StringIO())
    assert not AnalyticsMonthlyPublication.objects.exists()
    assert not AnalyticsPrivacyRelease.objects.exists()


@pytest.mark.parametrize(
    "old_state", ["classified", "insufficient_data", "not_classified"]
)
def test_old_thematic_releases_are_uniformly_masked_without_resampling(
    institution_env, approved_themes, monkeypatch, old_state
):
    from apps.institutions import disclosure, privacy

    a, _ = institution_env
    monkeypatch.setattr(timezone, "now", lambda: REPORT_NOW)
    payload = monthly.withheld_payload()
    payload["knowledge"] = monthly.knowledge_state(old_state)
    if old_state == "classified":
        payload["knowledge"]["themes"] = [
            {"category": "deadlines", "state": "recurring"}
        ]
    row = AnalyticsMonthlyPublication.objects.create(
        institution=a.institution,
        month=MONTH,
        definitions_version=4,
        policy_version=disclosure.policy_version(),
        payload=payload,
    )
    monkeypatch.setattr(
        privacy, "discrete_laplace", lambda q: pytest.fail("Old release resampled")
    )
    result = metrics(a.api, month="2026-10")
    assert result["knowledge"] == monthly.knowledge_state("withheld_by_policy")
    assert result["publication"]["state"] == "published"
    assert result["publication"]["published_at"]
    assert result["utilization"] == payload["utilization"]
    row.refresh_from_db()
    assert row.payload == payload
    release = AnalyticsPrivacyRelease.objects.get()
    assert release.legacy and release.charge_ratio == "unknown"
    assert metrics(a.api, month="2026-10") == result


def test_absence_of_failure_marker_and_positive_marks_cannot_invent_history(
    institution_env, enabled, knowledge_domain, monkeypatch
):
    from dataclasses import replace

    from apps.conversations import knowledge_gap_domains
    from apps.conversations.models import (
        KnowledgeGapCaptureInterval,
        KnowledgeGapCoverageFailure,
    )
    from apps.institutions import disclosure

    a, _ = institution_env
    monkeypatch.setattr(timezone, "now", lambda: REPORT_NOW)
    monkeypatch.setattr(disclosure, "THEMES_CLASSIFIER_INDEPENDENTLY_VALIDATED", True)
    monkeypatch.setattr(disclosure, "THEMES_PRODUCT_PRIVACY_APPROVED", True)
    monkeypatch.setattr(
        knowledge_gap_domains,
        "DOMAIN_POLICIES",
        (
            replace(
                knowledge_domain,
                independently_validated=True,
                publication_approved=True,
                approved_from=knowledge_domain.effective_from,
            ),
        ),
    )
    KnowledgeGapCaptureEpoch.objects.update_or_create(
        taxonomy_version=2, defaults={"started_at": datetime(2026, 9, 1, tzinfo=UTC)}
    )
    for _ in range(20):
        KnowledgeGapMark.objects.create(
            institution=a.institution,
            month=MONTH,
            taxonomy_version=2,
            category="deadlines",
            conversation=conversation(a),
        )
    assert not KnowledgeGapCoverageFailure.objects.exists()
    assert not KnowledgeGapCaptureInterval.objects.exists()
    result = metrics(a.api, month="2026-10")
    assert result["knowledge"]["state"] == "not_classified"
    assert not KnowledgeGapCaptureInterval.objects.exists()


def test_private_turns_never_initialize_operational_history(
    institution_env, knowledge_domain, settings, monkeypatch
):
    from apps.conversations.models import KnowledgeGapCaptureInterval

    a, _ = institution_env
    settings.CLARUS_KNOWLEDGE_CAPTURE_ENABLED = True
    settings.CLARUS_KNOWLEDGE_CAPTURE_REVISION = "unrecorded-deployment"
    monkeypatch.setattr(timezone, "now", lambda: REPORT_NOW)
    KnowledgeGapCaptureEpoch.objects.update_or_create(
        taxonomy_version=2, defaults={"started_at": datetime(2026, 9, 1, tzinfo=UTC)}
    )
    response = message(conversation(a), "assistant")
    response.refresh_from_db()
    knowledge_gaps.capture(
        conversation=response.conversation, question=QUESTION, response=response
    )
    assert not KnowledgeGapCaptureInterval.objects.exists()
    assert not KnowledgeGapMark.objects.exists()


def test_publication_never_reads_private_failure_diagnostics(
    institution_env, approved_themes, monkeypatch
):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    a, _ = institution_env
    monkeypatch.setattr(timezone, "now", lambda: REPORT_NOW)
    with CaptureQueriesContext(connection) as queries:
        metrics(a.api, month="2026-10")
    assert not any(
        '"conversations_knowledgegapcoveragefailure"' in query["sql"]
        for query in queries
    )
