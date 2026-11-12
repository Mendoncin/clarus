"""D8: explicit capture authorization and bounded retention without publication."""

from datetime import UTC, date, datetime, timedelta
from io import StringIO
from zoneinfo import ZoneInfo

import pytest
from apps.conversations import knowledge_gaps, turns
from apps.conversations.knowledge_gap_retention import capture_authorized, mark_deadline
from apps.conversations.models import (
    Conversation,
    Feedback,
    KnowledgeGapCaptureEpoch,
    KnowledgeGapCoverageFailure,
    KnowledgeGapMark,
    Message,
)
from apps.documents.rag import INSUFFICIENT_CONTEXT_ANSWER, RAGResult
from apps.institutions import disclosure, monthly
from apps.institutions.models import AnalyticsMonthlyPublication
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import OperationalError
from django.utils import timezone

from .analytics_fixtures import institution_history as institution_history
from .knowledge_gap_coverage_fixtures import ensure_operational_history
from .knowledge_gap_fixtures import approved_themes as approved_themes_fixture
from .knowledge_gap_fixtures import capture_enabled as capture_enabled_fixture
from .knowledge_gap_fixtures import knowledge_domain as knowledge_domain_fixture
from .test_analytics_v4 import enabled as enabled_fixture
from .test_feedback import env as feedback_fixture
from .test_institution_activity_analytics import conversation, message
from .test_institution_analytics import REPORT_NOW
from .test_institution_users_api import institution_env as institution_fixture

institution_env = institution_fixture
feedback_env = feedback_fixture
enabled = enabled_fixture
knowledge_domain = knowledge_domain_fixture
approved_themes = approved_themes_fixture
capture_enabled = capture_enabled_fixture
pytestmark = pytest.mark.django_db
MONTH = date(2026, 10, 1)
DEADLINE = datetime(2026, 12, 16, tzinfo=UTC)
QUESTION = "Qual é o prazo para a emissão do cartão da biblioteca?"


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    monkeypatch.setattr(timezone, "now", lambda: REPORT_NOW)


def seed(a, *, month=MONTH, version=2, conv=None):
    return KnowledgeGapMark.objects.create(
        institution=a.institution,
        conversation=conv or conversation(a),
        month=month,
        category="deadlines",
        taxonomy_version=version,
    )


def original_response(a, *, when=datetime(2026, 10, 15, 15, 30, tzinfo=UTC)):
    """Actual in-window fallback turn; not an unpaired assistant message."""
    conv = conversation(a)
    message(conv, "user", when=when)
    response = message(
        conv, "assistant", when=when, content=INSUFFICIENT_CONTEXT_ANSWER
    )
    response.refresh_from_db()
    return response


def publication(a, at, version=4):
    row = AnalyticsMonthlyPublication.objects.create(
        institution=a.institution,
        month=MONTH,
        definitions_version=version,
        policy_version=disclosure.policy_version(),
        payload=monthly.withheld_payload(),
    )
    AnalyticsMonthlyPublication.objects.filter(pk=row.pk).update(published_at=at)
    return row


def test_capture_disabled_by_default_and_domain_or_publication_flags_do_not_enable_it(
    approved_themes, institution_env, monkeypatch
):
    a, _ = institution_env
    assert not capture_authorized()
    row = message(conversation(a), "assistant")
    row.refresh_from_db()

    def forbidden(*args, **kwargs):
        raise AssertionError("Classifier called while capture was blocked")

    monkeypatch.setattr(knowledge_gaps, "classify", forbidden)
    knowledge_gaps.capture(
        conversation=row.conversation, question=QUESTION, response=row
    )
    assert not KnowledgeGapMark.objects.exists()
    gap = KnowledgeGapCoverageFailure.objects.get()
    assert gap.institution_id == a.institution.pk and gap.month == MONTH
    assert set(gap.__dict__) - {"_state"} == {
        "id",
        "institution_id",
        "month",
        "taxonomy_version",
    }


@pytest.mark.parametrize("value", [False, None, "true", "1", 1])
def test_only_explicit_server_boolean_authorizes_capture(
    institution_env, settings, value
):
    a, _ = institution_env
    settings.CLARUS_KNOWLEDGE_CAPTURE_ENABLED = value
    row = message(conversation(a), "assistant")
    row.refresh_from_db()
    knowledge_gaps.capture(
        conversation=row.conversation, question=QUESTION, response=row
    )
    assert not capture_authorized() and not KnowledgeGapMark.objects.exists()


def test_authorized_capture_is_independent_of_publication(
    knowledge_domain, institution_env, settings, capture_enabled
):
    a, _ = institution_env
    settings.CLARUS_KNOWLEDGE_CAPTURE_ENABLED = True
    row = original_response(a)
    knowledge_gaps.capture(
        conversation=row.conversation, question=QUESTION, response=row
    )
    mark = KnowledgeGapMark.objects.get()
    assert mark.category == "deadlines" and mark.institution_id == a.institution.pk
    assert not disclosure.authorized("activity") and not disclosure.authorized("themes")
    assert not AnalyticsMonthlyPublication.objects.exists()
    assert (
        a.api.get(
            "/api/institution/analytics/", {"capture_enabled": "true"}
        ).status_code
        == 400
    )


@pytest.mark.parametrize("channel", ["chat", "widget", "integration"])
@pytest.mark.parametrize("capture", [False, True])
def test_real_channel_turns_work_with_capture_on_or_off(
    feedback_env, settings, monkeypatch, channel, capture
):
    e = feedback_env
    settings.CLARUS_KNOWLEDGE_CAPTURE_ENABLED = capture
    ensure_operational_history(settings)
    monkeypatch.setattr(
        turns,
        "answer_question",
        lambda **kwargs: RAGResult(
            "insufficient_context", INSUFFICIENT_CONTEXT_ANSWER, (), None, None
        ),
    )
    c = e.channels[channel]
    before = c.conversation.messages.count()
    response = c.client.post(c.history, {"content": QUESTION}, format="json")
    assert response.status_code == 201, response.data
    assert response.data["status"] == "insufficient_context"
    assert c.conversation.messages.count() == before + 2
    marks = KnowledgeGapMark.objects.filter(conversation=c.conversation)
    assert marks.count() == int(capture)
    assert not AnalyticsMonthlyPublication.objects.exists()
    assert not disclosure.authorized("activity") and not disclosure.authorized("themes")


@pytest.mark.parametrize(
    "month,deadline",
    [
        (date(2026, 1, 1), datetime(2026, 3, 18, tzinfo=UTC)),
        (date(2024, 2, 1), datetime(2024, 4, 15, tzinfo=UTC)),
        (date(2026, 12, 1), datetime(2027, 2, 15, tzinfo=UTC)),
        (MONTH, DEADLINE),
    ],
)
def test_unpublished_deadline_uses_complete_utc_month_and_inclusive_expiry(
    institution_env, month, deadline
):
    a, _ = institution_env
    seed(a, month=month)
    with timezone.override("America/Bahia"):
        assert mark_deadline(institution_id=a.institution.pk, month=month) == deadline
        assert monthly.cleanup_marks(now=deadline - timedelta(microseconds=1)) == 0
        assert (
            monthly.cleanup_marks(now=deadline.astimezone(ZoneInfo("America/Bahia")))
            == 1
        )
    assert monthly.cleanup_marks(now=deadline + timedelta(days=1)) == 0


def test_unpublished_all_versions_and_inactive_institutions_cleaned_with_flags_off(
    institution_env,
):
    a, b = institution_env
    seed(a, version=1)
    seed(a, version=2)
    seed(b)
    recent = seed(a, month=date(2026, 11, 1))
    b.institution.is_active = False
    b.institution.save(update_fields=["is_active"])
    assert not disclosure.authorized("activity") and not disclosure.authorized("themes")
    assert not capture_authorized()
    assert monthly.cleanup_marks(now=DEADLINE) == 3
    assert list(KnowledgeGapMark.objects.values_list("pk", flat=True)) == [recent.pk]
    assert KnowledgeGapCoverageFailure.objects.filter(
        institution=a.institution, month=MONTH, taxonomy_version=1
    ).exists()
    assert KnowledgeGapCoverageFailure.objects.filter(
        institution=a.institution, month=MONTH, taxonomy_version=2
    ).exists()
    assert KnowledgeGapCoverageFailure.objects.filter(
        institution=b.institution, month=MONTH
    ).exists()
    assert not AnalyticsMonthlyPublication.objects.exists()


def test_first_publication_across_versions_sets_most_restrictive_deadline(
    institution_env,
):
    a, _ = institution_env
    seed(a)
    early = datetime(2026, 11, 8, tzinfo=UTC)
    publication(a, datetime(2026, 11, 20, tzinfo=UTC), version=4)
    publication(a, early, version=3)
    expected = early + timedelta(days=30)
    assert mark_deadline(institution_id=a.institution.pk, month=MONTH) == expected
    assert monthly.cleanup_marks(now=expected - timedelta(microseconds=1)) == 0
    assert monthly.cleanup_marks(now=expected) == 1


def test_late_publication_never_extends_unpublished_cap(institution_env):
    a, _ = institution_env
    seed(a)
    publication(a, datetime(2026, 12, 10, tzinfo=UTC))
    assert mark_deadline(institution_id=a.institution.pk, month=MONTH) == DEADLINE
    assert monthly.cleanup_marks(now=DEADLINE) == 1


def test_cleanup_preserves_complete_conversation_message_feedback_and_snapshot_records(
    institution_env,
):
    a, _ = institution_env
    conv = conversation(a)
    message(conv, "user")
    answer = message(conv, "assistant")
    Feedback.objects.create(
        institution=a.institution, message=answer, rating="positive"
    )
    seed(a, conv=conv)
    publication(a, REPORT_NOW)
    models = (Conversation, Message, Feedback, AnalyticsMonthlyPublication)
    before = [list(model.objects.order_by("pk").values()) for model in models]
    assert monthly.cleanup_marks(now=DEADLINE) == 1
    assert [list(model.objects.order_by("pk").values()) for model in models] == before


@pytest.mark.parametrize(
    "setting,value",
    [
        ("CLARUS_KNOWLEDGE_RETENTION_DAYS", 7),
        ("CLARUS_KNOWLEDGE_UNPUBLISHED_RETENTION_DAYS", 10),
    ],
)
def test_retention_can_be_shortened_by_server_configuration(
    institution_env, settings, setting, value
):
    a, _ = institution_env
    seed(a)
    setattr(settings, setting, value)
    if setting == "CLARUS_KNOWLEDGE_RETENTION_DAYS":
        publication(a, REPORT_NOW)
        expected = REPORT_NOW + timedelta(days=7)
    else:
        expected = datetime(2026, 11, 11, tzinfo=UTC)
    assert mark_deadline(institution_id=a.institution.pk, month=MONTH) == expected
    assert monthly.cleanup_marks(now=expected) == 1


@pytest.mark.parametrize(
    "setting,value",
    [
        ("CLARUS_KNOWLEDGE_RETENTION_DAYS", 31),
        ("CLARUS_KNOWLEDGE_UNPUBLISHED_RETENTION_DAYS", 46),
        ("CLARUS_KNOWLEDGE_UNPUBLISHED_RETENTION_DAYS", -1),
        ("CLARUS_KNOWLEDGE_UNPUBLISHED_RETENTION_DAYS", True),
    ],
)
def test_invalid_policy_fails_without_deleting_records(
    institution_env, settings, setting, value
):
    a, _ = institution_env
    mark = seed(a)
    setattr(settings, setting, value)
    with pytest.raises(ValueError):
        monthly.cleanup_marks(now=DEADLINE)
    assert KnowledgeGapMark.objects.filter(pk=mark.pk).exists()
    with pytest.raises(CommandError):
        call_command("analytics_monthly", check_retention=True, stdout=StringIO())


def test_deletion_and_coverage_invalidation_roll_back_together(
    institution_env, monkeypatch
):
    a, _ = institution_env
    mark = seed(a)

    def fail(**kwargs):
        raise OperationalError("Synthetic coverage storage failure")

    monkeypatch.setattr(KnowledgeGapCoverageFailure.objects, "get_or_create", fail)
    with pytest.raises(OperationalError):
        monthly.cleanup_marks(now=DEADLINE)
    assert KnowledgeGapMark.objects.filter(pk=mark.pk).exists()


def test_expired_marks_cannot_be_recaptured(
    institution_env, settings, monkeypatch, capture_enabled
):
    a, _ = institution_env
    settings.CLARUS_KNOWLEDGE_CAPTURE_ENABLED = True
    row = original_response(a)
    monkeypatch.setattr(timezone, "now", lambda: DEADLINE)

    def forbidden(*args, **kwargs):
        raise AssertionError("Expired question was classified")

    monkeypatch.setattr(knowledge_gaps, "classify", forbidden)
    knowledge_gaps.capture(
        conversation=row.conversation, question=QUESTION, response=row
    )
    assert not KnowledgeGapMark.objects.exists()
    assert KnowledgeGapCoverageFailure.objects.filter(
        institution=a.institution, month=MONTH
    ).exists()


def test_purged_or_overdue_month_never_consolidates_as_complete(
    approved_themes, institution_env, monkeypatch
):
    a, _ = institution_env
    KnowledgeGapCaptureEpoch.objects.update_or_create(
        taxonomy_version=2, defaults={"started_at": datetime(2026, 9, 1, tzinfo=UTC)}
    )
    for _ in range(20):
        seed(a)
    assert (
        monthly.protected_knowledge(
            institution_id=a.institution.pk,
            month=MONTH,
            now=DEADLINE - timedelta(microseconds=1),
        )["state"]
        == "classified"
    )
    monkeypatch.setattr(timezone, "now", lambda: DEADLINE)
    assert (
        monthly.protected_knowledge(
            institution_id=a.institution.pk,
            month=MONTH,
            now=DEADLINE - timedelta(microseconds=1),
        )["state"]
        == "not_classified"
    )
    assert (
        monthly.protected_knowledge(
            institution_id=a.institution.pk, month=MONTH, now=DEADLINE
        )["state"]
        == "not_classified"
    )
    assert monthly.cleanup_marks(now=DEADLINE) == 20
    # Even extending a later proposed configuration cannot restore lost data.
    monkeypatch.setattr(timezone, "now", lambda: REPORT_NOW)
    assert (
        monthly.protected_knowledge(institution_id=a.institution.pk, month=MONTH)[
            "state"
        ]
        == "not_classified"
    )
    pub = monthly.publish_month(
        institution_id=a.institution.pk, month=MONTH, now=DEADLINE
    )
    assert pub.payload["knowledge"]["state"] == "not_classified"


def test_unrecorded_capture_transition_fails_closed(
    approved_themes, institution_env, settings
):
    a, _ = institution_env
    row = message(conversation(a), "assistant")
    row.refresh_from_db()
    knowledge_gaps.capture(
        conversation=row.conversation, question=QUESTION, response=row
    )
    settings.CLARUS_KNOWLEDGE_CAPTURE_ENABLED = True
    knowledge_gaps.capture(
        conversation=row.conversation, question=QUESTION, response=row
    )
    assert not KnowledgeGapMark.objects.filter(conversation=row.conversation).exists()
    KnowledgeGapCaptureEpoch.objects.update_or_create(
        taxonomy_version=2, defaults={"started_at": datetime(2026, 9, 1, tzinfo=UTC)}
    )
    for _ in range(20):
        seed(a)
    assert (
        monthly.protected_knowledge(institution_id=a.institution.pk, month=MONTH)[
            "state"
        ]
        == "not_classified"
    )


def test_check_retention_is_read_only_and_does_not_claim_a_schedule(
    django_assert_num_queries,
):
    out = StringIO()
    with django_assert_num_queries(0):
        call_command("analytics_monthly", check_retention=True, stdout=out)
    assert "capture_enabled=false" in out.getvalue()
    assert "published_retention_days=30" in out.getvalue()
    assert "unpublished_retention_days=45" in out.getvalue()
    assert "schedule=external_not_verified" in out.getvalue()


def test_cleanup_only_never_calls_publication(institution_env, monkeypatch):
    from importlib import import_module

    command = import_module("apps.institutions.management.commands.analytics_monthly")
    a, _ = institution_env
    seed(a)
    monkeypatch.setattr(timezone, "now", lambda: DEADLINE)

    def forbidden(**kwargs):
        raise AssertionError("Cleanup attempted publication")

    monkeypatch.setattr(command, "publish_month", forbidden)
    call_command("analytics_monthly", cleanup_only=True, stdout=StringIO())
    assert (
        not KnowledgeGapMark.objects.exists()
        and not AnalyticsMonthlyPublication.objects.exists()
    )


def test_publication_failure_cannot_prevent_cleanup(institution_env, monkeypatch):
    from importlib import import_module

    command = import_module("apps.institutions.management.commands.analytics_monthly")
    a, _ = institution_env
    seed(a)
    monkeypatch.setattr(timezone, "now", lambda: DEADLINE)

    def fail(**kwargs):
        raise OperationalError("Synthetic publication failure")

    monkeypatch.setattr(command, "publish_month", fail)
    with pytest.raises(CommandError, match="Analytics publication failed"):
        call_command("analytics_monthly", month="2026-10", stdout=StringIO())
    assert not KnowledgeGapMark.objects.exists()


def test_ten_day_expiry_survives_increase_and_fresh_execution_without_cleanup(
    institution_env, approved_themes, settings, monkeypatch
):
    from importlib import reload

    from apps.conversations import knowledge_gap_retention as retention
    from apps.conversations.models import KnowledgeGapRetentionScope

    a, _ = institution_env
    settings.CLARUS_KNOWLEDGE_CAPTURE_ENABLED = True
    ensure_operational_history(settings)
    settings.CLARUS_KNOWLEDGE_UNPUBLISHED_RETENTION_DAYS = 10
    from apps.conversations.knowledge_gap_coverage import record_transition

    record_transition(workers_quiesced=True, certify_previous=True)
    KnowledgeGapCaptureEpoch.objects.update_or_create(
        taxonomy_version=2, defaults={"started_at": datetime(2026, 9, 1, tzinfo=UTC)}
    )
    # Real capture establishes the limit before expiry (no cleanup invocation).
    for _ in range(20):
        row = original_response(a)
        knowledge_gaps.capture(
            conversation=row.conversation, question=QUESTION, response=row
        )
    deadline = datetime(2026, 11, 11, tzinfo=UTC)
    assert (
        KnowledgeGapRetentionScope.objects.get(
            institution=a.institution, month=MONTH, cohort_month=MONTH
        ).deadline
        == deadline
    )
    assert (
        monthly.protected_knowledge(institution_id=a.institution.pk, month=MONTH)[
            "state"
        ]
        == "classified"
    )
    monkeypatch.setattr(timezone, "now", lambda: deadline)
    assert (
        monthly.protected_knowledge(institution_id=a.institution.pk, month=MONTH)[
            "state"
        ]
        == "not_classified"
    )
    assert KnowledgeGapMark.objects.count() == 20  # Physical records still exist.
    settings.CLARUS_KNOWLEDGE_UNPUBLISHED_RETENTION_DAYS = 45
    record_transition(workers_quiesced=True, certify_previous=True)
    reload(retention)  # Fresh module/execution, no cached expiry or deadline.
    assert (
        retention.mark_deadline(institution_id=a.institution.pk, month=MONTH)
        == deadline
    )
    assert (
        monthly.protected_knowledge(institution_id=a.institution.pk, month=MONTH)[
            "state"
        ]
        == "not_classified"
    )
    assert KnowledgeGapMark.objects.count() == 20
    # Both a later definition and a later taxonomy remain blocked by the same scope.
    monkeypatch.setattr(disclosure, "DEFINITIONS_VERSION", 5)
    snapshot = monthly.publish_month(
        institution_id=a.institution.pk, month=MONTH, now=deadline
    )
    assert snapshot.payload["knowledge"]["state"] == "not_classified"
    assert snapshot.payload["knowledge"]["themes"] == []
    monkeypatch.setattr(monthly, "TAXONOMY_VERSION", 3)
    assert (
        monthly.protected_knowledge(institution_id=a.institution.pk, month=MONTH)[
            "state"
        ]
        == "not_classified"
    )
    monkeypatch.setattr(knowledge_gaps, "TAXONOMY_VERSION", 3)
    row = message(conversation(a), "assistant")
    row.refresh_from_db()
    monkeypatch.setattr(
        knowledge_gaps,
        "classify",
        lambda *a, **k: pytest.fail("Expired capture classified"),
    )
    knowledge_gaps.capture(
        conversation=row.conversation, question=QUESTION, response=row
    )
    assert KnowledgeGapMark.objects.count() == 20
    assert monthly.cleanup_marks(now=deadline) == 20
    assert monthly.cleanup_marks(now=deadline) == 0
    assert (
        KnowledgeGapRetentionScope.objects.get(
            institution=a.institution, month=MONTH, cohort_month=MONTH
        ).deadline
        == deadline
    )


def test_established_deadline_cannot_extend_even_before_expiry(
    institution_env, settings
):
    a, _ = institution_env
    settings.CLARUS_KNOWLEDGE_UNPUBLISHED_RETENTION_DAYS = 10
    scope = {"institution_id": a.institution.pk, "month": MONTH}
    first = mark_deadline(**scope)
    settings.CLARUS_KNOWLEDGE_UNPUBLISHED_RETENTION_DAYS = 45
    assert mark_deadline(**scope) == first
    settings.CLARUS_KNOWLEDGE_UNPUBLISHED_RETENTION_DAYS = 5
    tighter = mark_deadline(**scope)
    assert tighter < first
    settings.CLARUS_KNOWLEDGE_UNPUBLISHED_RETENTION_DAYS = 45
    assert mark_deadline(**scope) == tighter
    # A separate recent month remains eligible under its own deadline.
    assert (
        mark_deadline(institution_id=a.institution.pk, month=date(2026, 11, 1))
        > DEADLINE
    )


def test_real_publication_establishes_limit_before_snapshot_deletion(
    institution_env, enabled, settings
):
    a, _ = institution_env
    seed(a)
    settings.CLARUS_KNOWLEDGE_RETENTION_DAYS = 1
    snapshot = monthly.publish_month(
        institution_id=a.institution.pk, month=MONTH, now=REPORT_NOW
    )
    expected = REPORT_NOW + timedelta(days=1)
    snapshot.delete()
    settings.CLARUS_KNOWLEDGE_RETENTION_DAYS = 30
    assert mark_deadline(institution_id=a.institution.pk, month=MONTH) == expected
    assert KnowledgeGapMark.objects.count() == 1
    assert monthly.cleanup_marks(now=expected) == 1


def test_expiry_after_deleted_old_definition_blocks_new_snapshot(
    institution_env, approved_themes, settings, monkeypatch
):
    a, _ = institution_env
    for _ in range(20):
        seed(a)
    settings.CLARUS_KNOWLEDGE_RETENTION_DAYS = 0
    snapshot = monthly.publish_month(
        institution_id=a.institution.pk, month=MONTH, now=REPORT_NOW
    )
    assert snapshot.payload["knowledge"]["state"] == "not_classified"
    snapshot.delete()
    settings.CLARUS_KNOWLEDGE_RETENTION_DAYS = 30
    monkeypatch.setattr(disclosure, "DEFINITIONS_VERSION", 5)
    snapshot = monthly.publish_month(
        institution_id=a.institution.pk, month=MONTH, now=REPORT_NOW
    )
    assert snapshot is None  # A spent month cannot obtain another independent release.
    assert (
        monthly.protected_knowledge(institution_id=a.institution.pk, month=MONTH)[
            "state"
        ]
        == "not_classified"
    )
    assert KnowledgeGapMark.objects.count() == 20


def test_cleanup_failure_rolls_back_new_deadline_and_deletion(
    institution_env, monkeypatch
):
    from apps.conversations.models import KnowledgeGapRetentionScope

    a, _ = institution_env
    mark = seed(a)
    from django.db.models.query import QuerySet

    delete = QuerySet.delete

    def fail_after_delete(query):
        result = delete(query)
        if query.model is KnowledgeGapMark:
            raise OperationalError("Synthetic failure after physical deletion")
        return result

    monkeypatch.setattr(QuerySet, "delete", fail_after_delete)
    stats = monthly.CleanupStats()
    with pytest.raises(OperationalError):
        monthly.cleanup_marks(now=DEADLINE, stats=stats)
    assert KnowledgeGapMark.objects.filter(pk=mark.pk).exists()
    assert not KnowledgeGapCoverageFailure.objects.exists()
    assert not KnowledgeGapRetentionScope.objects.exists()
    assert stats == monthly.CleanupStats()


def cleanup_fields(output):
    return dict(line.split("=", 1) for line in output.splitlines() if "=" in line)


def test_cleanup_command_reports_exact_committed_counts_and_utc(
    institution_env, monkeypatch
):
    a, b = institution_env
    seed(a, version=1)
    seed(a, version=2)
    seed(b)
    seed(a, month=date(2026, 11, 1))
    monkeypatch.setattr(
        timezone, "now", lambda: DEADLINE.astimezone(ZoneInfo("America/Bahia"))
    )
    out = StringIO()
    call_command("analytics_monthly", cleanup_only=True, stdout=out)
    fields = cleanup_fields(out.getvalue())
    assert fields == {
        "status": "success",
        "completed_at": "2026-12-16T00:00:00Z",
        "deleted_marks": "3",
        "processed_scopes": "3",
        "affected_scopes": "2",
    }
    assert datetime.fromisoformat(fields["completed_at"]).utcoffset() == timedelta(0)
    assert KnowledgeGapMark.objects.count() == 1
    assert not AnalyticsMonthlyPublication.objects.exists()
    out = StringIO()
    call_command("analytics_monthly", cleanup_only=True, stdout=out)
    assert cleanup_fields(out.getvalue()) == {
        **fields,
        "deleted_marks": "0",
        "processed_scopes": "1",
        "affected_scopes": "0",
    }
    assert QUESTION not in out.getvalue() and "deadlines" not in out.getvalue()


def test_empty_cleanup_is_success():
    out = StringIO()
    call_command("analytics_monthly", cleanup_only=True, stdout=out)
    fields = cleanup_fields(out.getvalue())
    assert fields["status"] == "success"
    assert (
        fields["deleted_marks"]
        == fields["processed_scopes"]
        == fields["affected_scopes"]
        == "0"
    )


def test_cleanup_command_failure_has_nonzero_exit_and_sanitized_output(
    institution_env, monkeypatch
):
    a, _ = institution_env
    seed(a)
    monkeypatch.setattr(timezone, "now", lambda: DEADLINE)

    def fail(**kwargs):
        raise OperationalError("PRIVATE SQL / question / conversation=99")

    monkeypatch.setattr(KnowledgeGapCoverageFailure.objects, "get_or_create", fail)
    out, err = StringIO(), StringIO()
    with pytest.raises(CommandError) as error:
        call_command("analytics_monthly", cleanup_only=True, stdout=out, stderr=err)
    assert error.value.returncode == 1
    fields = cleanup_fields(err.getvalue())
    assert fields["status"] == "failure"
    assert (
        fields["deleted_marks"]
        == fields["processed_scopes"]
        == fields["affected_scopes"]
        == "0"
    )
    assert "completed_at" in fields
    assert "PRIVATE" not in err.getvalue() + str(error.value)
    assert '"state": "failed"' in out.getvalue()
    assert "PRIVATE" not in out.getvalue()
    assert KnowledgeGapMark.objects.count() == 1


@pytest.mark.django_db(transaction=True)
def test_failed_cleanup_reports_only_scopes_already_committed(
    institution_env, monkeypatch
):
    a, b = institution_env
    seed(a)
    seed(b)
    seed(b)
    original = KnowledgeGapCoverageFailure.objects.get_or_create
    attempts = 0

    def fail_second_scope(**kwargs):
        nonlocal attempts
        attempts += 1
        if attempts == 2:
            raise OperationalError("PRIVATE failure in later scope")
        return original(**kwargs)

    monkeypatch.setattr(
        KnowledgeGapCoverageFailure.objects, "get_or_create", fail_second_scope
    )
    monkeypatch.setattr(timezone, "now", lambda: DEADLINE)
    err = StringIO()
    with pytest.raises(CommandError):
        call_command(
            "analytics_monthly", cleanup_only=True, stdout=StringIO(), stderr=err
        )
    fields = cleanup_fields(err.getvalue())
    assert fields["status"] == "failure"
    assert int(fields["deleted_marks"]) == 3 - KnowledgeGapMark.objects.count()
    assert int(fields["deleted_marks"]) > 0
    assert fields["processed_scopes"] == fields["affected_scopes"] == "1"
    assert "PRIVATE" not in err.getvalue()
