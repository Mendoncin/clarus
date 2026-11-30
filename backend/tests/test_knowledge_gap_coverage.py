"""N1 neighboring-world reproduction and regression (synthetic faults only)."""

from copy import deepcopy
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import UUID

import pytest
from apps.conversations import knowledge_gaps, turns
from apps.conversations.knowledge_gap_coverage import record_transition
from apps.conversations.models import (
    KnowledgeGapCaptureEpoch,
    KnowledgeGapCaptureInterval,
    KnowledgeGapCoverageFailure,
    KnowledgeGapMark,
)
from apps.documents.rag import INSUFFICIENT_CONTEXT_ANSWER, RAGResult
from apps.institutions import monthly
from apps.institutions.models import (
    AnalyticsMonthlyPublication,
    AnalyticsPrivacyRelease,
)
from django.db import OperationalError, transaction
from django.utils import timezone

from .analytics_fixtures import institution_history as institution_history
from .analytics_fixtures import publish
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


@pytest.fixture
def current_capture_interval(capture_enabled, knowledge_domain, monkeypatch):
    """Real transition with a watermark strictly before every new private event."""
    started = datetime(2026, 11, 2, tzinfo=UTC)
    monkeypatch.setattr(timezone, "now", lambda: started)
    interval = record_transition(workers_quiesced=True, certify_previous=True)
    monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 11, 10, tzinfo=UTC))
    monkeypatch.setattr(
        turns,
        "answer_question",
        lambda **kwargs: RAGResult(
            "insufficient_context", INSUFFICIENT_CONTEXT_ANSWER, (), None, None
        ),
    )
    return interval


@pytest.mark.parametrize("mismatch", ["missing_revision", "revision", "retention"])
def test_t2_global_flag_alone_cannot_authorize_capture(
    institution_env, current_capture_interval, settings, monkeypatch, mismatch
):
    a, _ = institution_env
    classifier = Mock(wraps=knowledge_gaps.classify)
    monkeypatch.setattr(knowledge_gaps, "classify", classifier)

    # Positive control: the real classifier and storage accept this same domain,
    # clock and question when the worker matches the operational configuration.
    valid = conversation(a)
    turns.ask(user=a.member, conversation_id=valid.pk, question=QUESTION)
    assert KnowledgeGapMark.objects.get(conversation=valid).category == "deadlines"
    classifier.assert_called_once()
    marks = list(KnowledgeGapMark.objects.order_by("pk").values())
    history = list(KnowledgeGapCaptureInterval.objects.order_by("pk").values())
    classifier.reset_mock()

    if mismatch == "missing_revision":
        settings.CLARUS_KNOWLEDGE_CAPTURE_REVISION = ""
    elif mismatch == "revision":
        settings.CLARUS_KNOWLEDGE_CAPTURE_REVISION = "unrecorded-worker"
    else:
        settings.CLARUS_KNOWLEDGE_UNPUBLISHED_RETENTION_DAYS = 10
    assert settings.CLARUS_KNOWLEDGE_CAPTURE_ENABLED is True

    invalid = conversation(a)
    turns.ask(user=a.member, conversation_id=invalid.pk, question=QUESTION)
    # N19 can still be stopped by the second guard before persistence. Checking
    # that classification never began also detects bypass of the first guard.
    classifier.assert_not_called()
    assert list(KnowledgeGapMark.objects.order_by("pk").values()) == marks
    assert list(KnowledgeGapCaptureInterval.objects.order_by("pk").values()) == history
    assert KnowledgeGapCoverageFailure.objects.filter(
        institution=a.institution, month=date(2026, 11, 1), taxonomy_version=2
    ).exists()


@pytest.mark.parametrize(
    "outcome,clock_skew_days",
    [
        ("classified", 0),
        ("classified", 1),
        ("classifier_error", 0),
        ("classifier_error", 1),
        ("storage_error", 1),
        ("future_event", -1),
    ],
)
def test_t3_private_turn_and_recovery_do_not_advance_operational_watermark(
    institution_env, current_capture_interval, monkeypatch, outcome, clock_skew_days
):
    a, _ = institution_env
    event_at = timezone.now()
    capture_at = event_at + timedelta(days=clock_skew_days)
    interval = current_capture_interval
    assert (
        interval.started_at == interval.retention_checked_at < min(event_at, capture_at)
    )
    history = list(KnowledgeGapCaptureInterval.objects.order_by("pk").values())
    # Message timestamps follow the event clock; only the capture worker has the
    # controlled skew. Both clocks remain after the start of the open interval.
    monkeypatch.setattr(
        knowledge_gaps, "timezone", SimpleNamespace(now=lambda: capture_at)
    )
    classifier = Mock(wraps=knowledge_gaps.classify)
    if outcome == "classifier_error":
        classifier.side_effect = RuntimeError("Synthetic classifier fault")
    elif outcome == "storage_error":
        monkeypatch.setattr(
            KnowledgeGapMark.objects,
            "get_or_create",
            Mock(side_effect=OperationalError("Synthetic mark storage fault")),
        )
    monkeypatch.setattr(knowledge_gaps, "classify", classifier)

    conv = conversation(a, created=event_at)
    user, response = turns.ask(
        user=a.member, conversation_id=conv.pk, question=QUESTION
    )
    user.refresh_from_db()
    response.refresh_from_db()
    assert user.created_at == response.created_at == event_at
    assert user.content == QUESTION and response.content == INSUFFICIENT_CONTEXT_ANSWER
    if outcome == "future_event":
        classifier.assert_not_called()
    else:
        classifier.assert_called_once()
    if outcome == "classified":
        assert KnowledgeGapMark.objects.get(conversation=conv).category == "deadlines"
        assert not KnowledgeGapCoverageFailure.objects.exists()
    else:
        assert not KnowledgeGapMark.objects.exists()
        assert KnowledgeGapCoverageFailure.objects.filter(
            institution=a.institution, month=date(2026, 11, 1), taxonomy_version=2
        ).exists()
    interval.refresh_from_db()
    assert interval.retention_checked_at == interval.started_at
    assert list(KnowledgeGapCaptureInterval.objects.order_by("pk").values()) == history

    # Positive control for the permitted operator path in this scenario.
    transition_at = max(event_at, capture_at) + timedelta(days=1)
    monkeypatch.setattr(timezone, "now", lambda: transition_at)
    with pytest.raises(ValueError, match="Drain"):
        record_transition()
    assert list(KnowledgeGapCaptureInterval.objects.order_by("pk").values()) == history
    next_interval = record_transition(workers_quiesced=True, certify_previous=True)
    interval.refresh_from_db()
    assert interval.ended_at == next_interval.started_at == transition_at
    assert interval.retention_checked_at == interval.started_at
    assert next_interval.retention_checked_at == transition_at


@pytest.mark.parametrize("clock_skew_days", [-1, 0, 1])
def test_t3_private_diagnostic_alone_does_not_advance_operational_watermark(
    institution_env, current_capture_interval, monkeypatch, clock_skew_days
):
    a, _ = institution_env
    diagnostic_at = timezone.now() + timedelta(days=clock_skew_days)
    interval = current_capture_interval
    assert interval.started_at == interval.retention_checked_at < diagnostic_at
    monkeypatch.setattr(
        knowledge_gaps, "timezone", SimpleNamespace(now=lambda: diagnostic_at)
    )
    history = list(KnowledgeGapCaptureInterval.objects.order_by("pk").values())
    scope = dict(
        institution_id=a.institution.pk, month=date(2026, 11, 1), taxonomy_version=2
    )
    # Exercise both a new diagnostic and an idempotent repeat, without a turn or
    # public report that could conceal which operation advanced the watermark.
    for _ in range(2):
        knowledge_gaps._diagnose(scope)
        assert KnowledgeGapCoverageFailure.objects.filter(**scope).count() == 1
        assert (
            list(KnowledgeGapCaptureInterval.objects.order_by("pk").values()) == history
        )
    assert not KnowledgeGapMark.objects.exists()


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
            assert publish(a) is not None
            response = a.api.get("/api/institution/analytics/", {"month": "2026-10"})
            assert response.status_code == 200
            worlds.append((deepcopy(response.json()), dict(response.items())))
            transaction.set_rollback(True)
    return worlds


def assert_neighbor_headers(left, right):
    # D-02/F-01 approved exception: independent server randomness only.
    left, right = dict(left), dict(right)
    for headers in (left, right):
        value = headers.pop("X-Request-ID")
        parsed = UUID(value)
        assert parsed.version == 4 and str(parsed) == value
    assert left == right


def test_n1_a_failed_contribution_has_identical_thematic_joint_output(
    institution_env, approved_themes, capture_enabled, monkeypatch
):
    a, _ = institution_env
    (left, left_headers), (right, right_headers) = neighboring_worlds(a, monkeypatch, 1)
    assert left == right  # Chosen base keeps the protected activity bands equal.
    assert_neighbor_headers(left_headers, right_headers)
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
    assert left == right
    assert_neighbor_headers(headers, other_headers)
    assert "Synthetic private" not in caplog.text
    assert FAULT not in str(right)
    assert right["knowledge"]["coverage"] == "partial"


@pytest.fixture
def additional_approved_domain(institution_env, knowledge_domain, monkeypatch):
    from dataclasses import replace

    from apps.assistants.models import Assistant

    from .f05_fixtures import simulated_approved_policy

    assistant = Assistant.objects.create(
        institution=institution_env[0].institution, name="Synthetic second domain"
    )
    return simulated_approved_policy(
        replace(knowledge_domain, assistant_id=assistant.pk), monkeypatch
    )


def test_n1_j_failure_does_not_discard_other_assistant_contributions(
    institution_env,
    approved_themes,
    capture_enabled,
    monkeypatch,
    additional_approved_domain,
):
    from apps.assistants.models import Assistant

    a, _ = institution_env
    assistant = Assistant.objects.get(pk=additional_approved_domain.assistant_id)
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
    assert publish(a) is not None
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
    assert publish(b) is not None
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
    AnalyticsPrivacyRelease.objects.create(
        institution=a.institution, month=MONTH, legacy=True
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


@pytest.mark.parametrize("safe_legacy", [False, True])
def test_absence_of_failure_marker_and_positive_marks_cannot_invent_history(
    institution_env, enabled, knowledge_domain, monkeypatch, safe_legacy
):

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
    from .f05_fixtures import simulated_approved_policy

    monkeypatch.setattr(
        knowledge_gap_domains,
        "DOMAIN_POLICIES",
        (simulated_approved_policy(knowledge_domain, monkeypatch),),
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
    if safe_legacy:
        # Hypothetical verified pre-F05 interval still requires N1 coverage.
        from apps.institutions import legacy_thematic_policy

        monkeypatch.setattr(
            legacy_thematic_policy,
            "VERIFIED_LEGACY_SAFE_BEFORE",
            datetime(2027, 1, 1, tzinfo=UTC),
        )
    assert publish(a) is not None
    result = metrics(a.api, month="2026-10")
    # RR-2 retires uncertain periods; positive marks cannot establish a safe
    # interval. The original N1 assertion remains for a posited safe interval.
    assert result["knowledge"]["state"] == (
        "not_classified" if safe_legacy else "withheld_by_policy"
    )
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
        assert publish(a) is not None
        metrics(a.api, month="2026-10")
    assert not any(
        '"conversations_knowledgegapcoveragefailure"' in query["sql"]
        for query in queries
    )
