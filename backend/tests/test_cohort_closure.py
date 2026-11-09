"""F04 closure regressions: independent selection, public states and T lifecycle."""

from datetime import UTC, date, datetime, timedelta
from io import StringIO
from unittest.mock import Mock

import pytest
from apps.conversations import knowledge_gap_domains as domains
from apps.conversations.knowledge_gap_coverage import public_deadline
from apps.conversations.knowledge_gap_retention import mark_deadline
from apps.conversations.models import (
    KnowledgeGapCaptureEpoch,
    KnowledgeGapCaptureInterval,
    KnowledgeGapMark,
    KnowledgeGapRetentionScope,
)
from apps.institutions import cohort_privacy as p
from apps.institutions import cohort_reporting as reporting
from apps.institutions import disclosure, privacy
from apps.institutions.cohort_api import (
    CohortFallbackSerializer,
    CohortVolumeSerializer,
)
from apps.institutions.models import (
    AnalyticsCohortRelease,
    AnalyticsCohortSnapshot,
    AnalyticsPrivacyRelease,
    Institution,
)
from apps.institutions.monthly import cleanup_marks
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from .cohort_privacy_fixtures import candidate
from .test_cohort_accounting import release
from .test_cohort_inputs import conversation, message
from .test_cohort_publication import MONTH, NOW, publish
from .test_cohort_publication import enabled as enabled_fixture
from .test_institution_users_api import institution_env as institution_fixture

institution_env = institution_fixture
enabled = enabled_fixture

pytestmark = pytest.mark.django_db(transaction=True)


def seed(tenant, month, family, cells, profile=None, *, legacy=False):
    profile = profile or p.profile_from_dict(candidate())
    row = release(profile, month, family)
    row.protected_cells = cells
    r = AnalyticsCohortRelease.objects.create(
        institution=tenant.institution, **vars(row)
    )
    payload = reporting.family_payload(family, cells, profile)
    if legacy:
        from apps.institutions.cohort_legacy import legacy_payload

        payload = legacy_payload(family, cells, profile)
    return AnalyticsCohortSnapshot.objects.create(
        release=r, definitions_version=5, payload=payload
    )


@pytest.mark.parametrize("offset", [-1, 0, 1])
@pytest.mark.parametrize("f_cells", [[0, 0], [-10000, 1], [10, 30], [200, 400]])
def test_f_gate_only_independent_h_exact_boundary(
    institution_env, enabled, monkeypatch, offset, f_cells
):
    a, _ = institution_env
    profile = reporting.configured_profile()
    gate = p.fallback_gate(profile.q("F"))
    for i, month in enumerate(reporting.quarter_months(MONTH)):
        seed(a, month, "H", [gate + offset if i == 0 else 0, 0, 0])
        seed(a, month, "F", f_cells)
    monkeypatch.setattr(
        privacy, "discrete_laplace", Mock(side_effect=AssertionError("redraw"))
    )
    with CaptureQueriesContext(connection) as queries:
        result = reporting.quarterly_payload(
            institution_id=a.institution.pk, start=MONTH, family="F"
        )
    assert len(AnalyticsCohortRelease.objects.all()) == 6
    assert not any(
        "conversations_message" in q["sql"] or "conversations_conversation" in q["sql"]
        for q in queries
    )
    if offset < 0:
        assert result == {"state": "insufficient_protected_evidence"}
    else:
        assert result["state"] == "interval"
        assert result["coverage_scope"] == "conditional_on_publication"
        assert result["width_bp"] == result["upper_bp"] - result["lower_bp"]
        if f_cells == [0, 0] or f_cells[0] < 0:
            assert result["width_bp"] == 10000  # No residual F width/denominator gate.


@pytest.mark.parametrize("missing_family", ["H", "F"])
def test_f_missing_inputs_not_zero(institution_env, enabled, missing_family):
    a, _ = institution_env
    for month in reporting.quarter_months(MONTH):
        for family in "HF":
            if family != missing_family or month != MONTH:
                seed(a, month, family, [1000] * p.FAMILIES[family])
    assert reporting.quarterly_payload(
        institution_id=a.institution.pk, start=MONTH, family="F"
    ) == {"state": "not_published"}


@pytest.mark.parametrize(
    "serializer,scope",
    [
        (CohortFallbackSerializer, "conditional_on_publication"),
        (CohortVolumeSerializer, "unconditional"),
    ],
)
def test_coverage_scope_required_with_coverage(serializer, scope):
    data = {"state": "interval", "coverage_percent": 95, "coverage_scope": scope}
    assert serializer(data=data).is_valid()
    del data["coverage_scope"]
    invalid = serializer(data=data)
    assert not invalid.is_valid()  # M07: removing scope must be detected.


@pytest.mark.parametrize("reason", ["deleted", "definition", "created"])
def test_permanent_h_unavailability_not_pending(institution_env, enabled, reason):
    a, _ = institution_env
    if reason == "created":
        Institution.objects.filter(pk=a.institution.pk).update(
            created_at=datetime(2026, 11, 1, tzinfo=UTC)
        )
    else:
        snapshot = publish(a)
        if reason == "deleted":
            snapshot.delete()
        else:
            snapshot.definitions_version = 123
            snapshot.save(update_fields=["definitions_version"])
    response = a.api.get("/api/institution/analytics/cohorts/", {"month": "2026-10"})
    assert response.status_code == 200
    assert response.data["utilization"]["conversations_started"] == {
        "state": "withheld_by_policy"
    }


def test_legacy_v2_snapshot_read_only_postprocessing(
    institution_env, enabled, monkeypatch
):
    a, _ = institution_env
    original = seed(a, MONTH, "H", [0, -1, 0], legacy=True)
    stored = original.payload.copy()
    monkeypatch.setattr(
        privacy, "discrete_laplace", Mock(side_effect=AssertionError("legacy redraw"))
    )
    response = a.api.get("/api/institution/analytics/cohorts/", {"month": "2026-10"})
    volume = response.data["utilization"]["conversations_started"]
    assert volume["state"] == "interval" and volume["limited_utility"]
    assert volume["coverage_scope"] == "unconditional"
    assert (
        response.data["utilization"]["question_intensity"]["state"]
        == "insufficient_protected_evidence"
    )
    original.refresh_from_db()
    assert original.payload == stored
    assert AnalyticsCohortRelease.objects.count() == 1


@pytest.mark.parametrize("malformed", [False, True])
def test_command_isolates_legacy_or_invalid_ledger(institution_env, enabled, malformed):
    a, b = institution_env
    if malformed:
        row = release(reporting.configured_profile())
        row.charge_ratio = "invalid"
        AnalyticsCohortRelease.objects.create(institution=a.institution, **vars(row))
    else:
        AnalyticsPrivacyRelease.objects.create(
            institution=a.institution, month=MONTH, legacy=True
        )
    output, errors = StringIO(), StringIO()
    if malformed:
        with pytest.raises(CommandError, match="institution failures"):
            call_command(
                "analytics_cohorts",
                month="2026-10",
                family="H",
                stdout=output,
                stderr=errors,
            )
        assert "failures=1" in output.getvalue()
        assert "invalid" not in errors.getvalue()
    else:
        call_command(
            "analytics_cohorts",
            month="2026-10",
            family="H",
            stdout=output,
            stderr=errors,
        )
    assert (
        AnalyticsCohortSnapshot.objects.get().release.institution_id == b.institution.pk
    )
    assert not AnalyticsCohortSnapshot.objects.filter(
        release__institution=a.institution
    ).exists()


@pytest.fixture
def thematic(institution_env, enabled, settings, monkeypatch, request):
    a, _ = institution_env
    settings.CLARUS_KNOWLEDGE_CAPTURE_ENABLED = True
    settings.CLARUS_ANALYTICS_THEMES_ENABLED = True
    monkeypatch.setattr(reporting, "THEMATIC_COHORT_COVERAGE_APPROVED", True)
    for name in (
        "THEMES_CLASSIFIER_INDEPENDENTLY_VALIDATED",
        "THEMES_PRODUCT_PRIVACY_APPROVED",
        "THEMES_RELEASE_APPROVED",
    ):
        monkeypatch.setattr(disclosure, name, True)
    settings.CLARUS_KNOWLEDGE_CAPTURE_REVISION = "synthetic-capture-v1"
    policy = domains.DomainPolicy(
        institution_id=a.institution.pk,
        assistant_id=a.assistant.pk,
        subjects=("a emissão do cartão da biblioteca",),
        categories=("deadlines",),
        effective_from=datetime(2026, 9, 1, tzinfo=UTC),
        independently_validated=True,
        publication_approved=True,
        approved_from=datetime(2026, 9, 1, tzinfo=UTC),
    )
    from apps.conversations.knowledge_gap_configuration import capture_digest

    from .f05_fixtures import simulated_approved_policy

    policies = (simulated_approved_policy(policy, monkeypatch),)
    if "additional_t_domain" in request.fixturenames:
        policies += (request.getfixturevalue("additional_t_domain"),)
    monkeypatch.setattr(domains, "DOMAIN_POLICIES", policies)
    KnowledgeGapCaptureEpoch.objects.create(
        taxonomy_version=2,
        started_at=datetime(2026, 9, 1, tzinfo=UTC),
        retention_owned_from=datetime(2026, 9, 1, tzinfo=UTC),
        retention_integrity_from=datetime(2026, 9, 1, tzinfo=UTC),
    )
    defect = getattr(request.node, "callspec", None)
    defect = defect.params.get("defect") if defect else None
    common = dict(
        configuration_digest=capture_digest(),
        revision=settings.CLARUS_KNOWLEDGE_CAPTURE_REVISION,
        taxonomy_version=2,
        enabled=True,
        published_retention_days=30,
        unpublished_retention_days=45,
    )
    KnowledgeGapCaptureInterval.objects.create(
        **common,
        started_at=datetime(2026, 9, 1, tzinfo=UTC),
        ended_at=datetime(2026, 11, 1, tzinfo=UTC),
        certified=True,
    )
    second = dict(common)
    if defect == "disabled":
        second["enabled"] = False
    if defect == "revision":
        second["revision"] = "unreviewed"
    KnowledgeGapCaptureInterval.objects.create(
        **second,
        started_at=datetime(2026, 11, 1, tzinfo=UTC)
        + timedelta(seconds=defect == "gap"),
        ended_at=datetime(2026, 11, 8, tzinfo=UTC),
        certified=defect != "uncertified",
    )
    KnowledgeGapCaptureInterval.objects.create(
        **common, started_at=datetime(2026, 11, 8, tzinfo=UTC)
    )
    monkeypatch.setattr(privacy, "discrete_laplace", lambda q: 0)
    from .f05_fixtures import prepare_test_cohorts

    prepare_test_cohorts([t.institution.pk for t in institution_env], through_year=2026)
    return a


@pytest.mark.parametrize(
    "gate", ["coverage", "classifier", "privacy", "release", "flag"]
)
def test_t_writer_each_approval_independently_required(
    thematic, settings, monkeypatch, gate
):
    if gate == "coverage":
        monkeypatch.setattr(reporting, "THEMATIC_COHORT_COVERAGE_APPROVED", False)
    elif gate == "flag":
        settings.CLARUS_ANALYTICS_THEMES_ENABLED = False
    else:
        name = {
            "classifier": "THEMES_CLASSIFIER_INDEPENDENTLY_VALIDATED",
            "privacy": "THEMES_PRODUCT_PRIVACY_APPROVED",
            "release": "THEMES_RELEASE_APPROVED",
        }[gate]
        monkeypatch.setattr(disclosure, name, False)
    monkeypatch.setattr(
        privacy,
        "discrete_laplace",
        Mock(side_effect=AssertionError("unauthorized T sample")),
    )
    before = list(KnowledgeGapRetentionScope.objects.order_by("pk").values())
    assert publish(thematic, "T") is None
    assert not AnalyticsCohortRelease.objects.exists()
    assert list(KnowledgeGapRetentionScope.objects.order_by("pk").values()) == before


def test_t_isolated_mode_alone_cannot_publish(
    institution_env, enabled, settings, monkeypatch
):
    a, _ = institution_env
    settings.CLARUS_ANALYTICS_THEMES_ENABLED = True
    assert not reporting.THEMATIC_COHORT_COVERAGE_APPROVED
    monkeypatch.setattr(
        privacy, "discrete_laplace", Mock(side_effect=AssertionError("T sample"))
    )
    assert publish(a, "T") is None
    assert not AnalyticsCohortRelease.objects.exists()


@pytest.mark.parametrize(
    "defect",
    ["none", "gap", "uncertified", "disabled", "revision", "domain", "expired"],
)
def test_t_full_writer_window_domains_and_retention(thematic, monkeypatch, defect):
    a = thematic
    now = NOW
    if defect == "domain":
        monkeypatch.setattr(domains, "DOMAIN_POLICIES", ())
    elif defect == "expired":
        now = datetime(2026, 12, 17, tzinfo=UTC)
        monkeypatch.setattr(timezone, "now", lambda: now)
    conv = conversation(a)
    message(conv, datetime(2026, 10, 31, tzinfo=UTC))
    mark_deadline(
        institution_id=a.institution.pk,
        month=date(2026, 11, 1),
        cohort_month=MONTH,
        now=now,
    )
    owner = KnowledgeGapRetentionScope.objects.get(
        institution=a.institution, month=date(2026, 11, 1), cohort_month=MONTH
    )
    for category in ("deadlines", "requirements"):
        KnowledgeGapMark.objects.create(
            institution=a.institution,
            conversation=conv,
            month=date(2026, 11, 1),
            cohort_month=MONTH,
            observation_days=7,
            taxonomy_version=2,
            category=category,
            retention_scope=owner,
        )
    snapshot = publish(a, "T", now=now)
    if defect != "none":
        assert snapshot is None
        assert not AnalyticsCohortRelease.objects.exists()
        return
    assert snapshot.release.protected_cells == [0, 0, 60, 0, 0]
    scopes = {
        s.month: s.deadline
        for s in KnowledgeGapRetentionScope.objects.filter(
            institution=a.institution, cohort_month=MONTH
        )
    }
    assert scopes[MONTH] == scopes[date(2026, 11, 1)] == NOW + timedelta(days=30)
    assert (
        a.api.get("/api/institution/analytics/cohorts/", {"month": "2026-10"}).data[
            "knowledge_gaps"
        ]["state"]
        == "withheld_by_policy"
    )
    # Deleting the snapshot cannot extend retention or redraw the family.
    snapshot.delete()
    assert publish(a, "T") is None
    for event_month in scopes:
        assert (
            public_deadline(
                institution_id=a.institution.pk,
                month=event_month,
                now=NOW,
                cohort_month=MONTH,
            )
            == scopes[event_month]
        )
        assert (
            mark_deadline(
                institution_id=a.institution.pk,
                month=event_month,
                now=NOW,
                cohort_month=MONTH,
            )
            == scopes[event_month]
        )
    before = (conv.messages.count(), type(conv).objects.count())
    cleanup_marks(now=NOW + timedelta(days=30))
    assert not KnowledgeGapMark.objects.exists()
    assert (conv.messages.count(), type(conv).objects.count()) == before
    # Empty scopes retain permanent monotonic deadlines after cleanup.
    assert {
        s.month: s.deadline
        for s in KnowledgeGapRetentionScope.objects.filter(
            institution=a.institution, cohort_month=MONTH
        )
    } == scopes


def test_t_snapshot_failure_rolls_back_deadlines_and_ledger(thematic, monkeypatch):
    before = list(KnowledgeGapRetentionScope.objects.order_by("pk").values())
    monkeypatch.setattr(
        AnalyticsCohortSnapshot.objects,
        "create",
        Mock(side_effect=RuntimeError("insert")),
    )
    with pytest.raises(RuntimeError):
        publish(thematic, "T")
    assert not AnalyticsCohortRelease.objects.exists()
    assert list(KnowledgeGapRetentionScope.objects.order_by("pk").values()) == before


def test_unconfigured_or_malformed_profiles_fail_closed(
    institution_env, enabled, settings
):
    for invalid in (
        None,
        {},
        {**candidate(), "q": None},
        {**candidate(), "observation_days": 8},
        {**candidate(), "effective_from": "2026-11-01"},
        {**candidate(), "ceiling_ratio": [0, 1]},
    ):
        settings.CLARUS_ANALYTICS_COHORT_PROFILE = invalid
        for family in "HFT":
            assert not reporting.authorized(family)
            assert publish(institution_env[0], family) is None
    assert not AnalyticsCohortRelease.objects.exists()


def test_future_profile_cannot_make_old_missing_month_pending(
    institution_env, enabled, settings
):
    settings.CLARUS_ANALYTICS_COHORT_PROFILE = p.p2_profile(
        effective_from="2027-01-01"
    ).as_dict()
    result = reporting.report(
        institution_id=institution_env[0].institution.pk, month=MONTH, now=NOW
    )
    assert (
        result["utilization"]["conversations_started"]["state"] == "withheld_by_policy"
    )


def test_command_continues_after_snapshot_exception(
    institution_env, enabled, monkeypatch
):
    a, b = institution_env
    original = AnalyticsCohortSnapshot.objects.create

    def insert(**kwargs):
        if kwargs["release"].institution_id == a.institution.pk:
            raise RuntimeError("private exception details must not be logged")
        return original(**kwargs)

    monkeypatch.setattr(AnalyticsCohortSnapshot.objects, "create", insert)
    output, errors = StringIO(), StringIO()
    with pytest.raises(CommandError):
        call_command(
            "analytics_cohorts",
            month="2026-10",
            family="H",
            stdout=output,
            stderr=errors,
        )
    assert AnalyticsCohortRelease.objects.get().institution_id == b.institution.pk
    assert AnalyticsCohortSnapshot.objects.count() == 1
    assert "private exception" not in errors.getvalue()


def test_t_policy_shortening_increases_and_expired_capture(
    thematic, settings, monkeypatch
):
    from apps.conversations import knowledge_gaps
    from apps.conversations.knowledge_gap_coverage import record_transition

    a = thematic
    snapshot = publish(a, "T")
    assert snapshot
    # Subsequent recorded policy decrease tightens both event-month scopes.
    settings.CLARUS_KNOWLEDGE_RETENTION_DAYS = 10
    record_transition(workers_quiesced=True, certify_previous=True)
    for month in reporting.capture_months(MONTH, reporting.configured_profile()):
        assert mark_deadline(
            institution_id=a.institution.pk, month=month, now=NOW, cohort_month=MONTH
        ) == NOW + timedelta(days=10)
    later = NOW + timedelta(days=11)
    monkeypatch.setattr(timezone, "now", lambda: later)
    settings.CLARUS_KNOWLEDGE_RETENTION_DAYS = 30
    record_transition(workers_quiesced=True, certify_previous=True)
    for month in reporting.capture_months(MONTH, reporting.configured_profile()):
        assert mark_deadline(
            institution_id=a.institution.pk, month=month, now=later, cohort_month=MONTH
        ) == NOW + timedelta(days=10)
    cleanup_marks(now=later)
    assert not KnowledgeGapMark.objects.exists()
    # Prospective capture also respects permanent expiry: no resurrection.
    conv = conversation(a)
    message(conv, datetime(2026, 10, 31, tzinfo=UTC))
    response = message(
        conv, datetime(2026, 11, 1, tzinfo=UTC), role="assistant", fallback=True
    )
    from apps.conversations.knowledge_gap_coverage import capture_configured

    assert capture_configured(event_at=later, now=later)
    classifier = Mock(return_value="deadlines")
    monkeypatch.setattr(knowledge_gaps, "classify", classifier)
    knowledge_gaps.capture(
        conversation=conv,
        question="Qual é o prazo para a emissão do cartão da biblioteca?",
        response=response,
    )
    assert not KnowledgeGapMark.objects.exists()
    assert AnalyticsCohortRelease.objects.count() == 1
    classifier.assert_not_called()


def test_p2_real_hft_cohort_cost_exact_no_slack_or_refund(
    thematic, settings, monkeypatch
):
    from apps.institutions.cohort_accounting import composed_cost

    a = thematic
    profile = p.p2_profile()
    settings.CLARUS_ANALYTICS_COHORT_PROFILE = profile.as_dict()
    draws = Mock(return_value=0)
    monkeypatch.setattr(privacy, "discrete_laplace", draws)
    for family in "HFT":
        assert publish(a, family)
    history = list(AnalyticsCohortRelease.objects.filter(institution=a.institution))
    assert composed_cost(MONTH, history) == profile.ceiling
    assert composed_cost(date(2026, 11, 1), history) == 1
    assert draws.call_count == 10
    AnalyticsCohortSnapshot.objects.all().delete()
    for family in "HFT":
        assert publish(a, family) is None
    assert draws.call_count == 10
    assert (
        composed_cost(MONTH, list(AnalyticsCohortRelease.objects.all()))
        == profile.ceiling
    )


@pytest.fixture
def additional_t_domain(institution_env, monkeypatch):
    from .f05_fixtures import simulated_approved_policy

    b = institution_env[1]
    return simulated_approved_policy(
        domains.DomainPolicy(
            institution_id=b.institution.pk,
            assistant_id=b.assistant.pk,
            subjects=("a emissão do cartão da biblioteca",),
            categories=("deadlines",),
            effective_from=datetime(2026, 9, 1, tzinfo=UTC),
        ),
        monkeypatch,
    )


def test_t_operational_availability_ignores_private_failures_and_marks(
    thematic, institution_env, monkeypatch, additional_t_domain
):
    from apps.conversations.models import KnowledgeGapCoverageFailure

    a = thematic
    b = institution_env[1]
    KnowledgeGapCoverageFailure.objects.create(
        institution=a.institution, month=MONTH, taxonomy_version=2
    )
    conv = conversation(a)
    message(conv, datetime(2026, 10, 31, tzinfo=UTC))
    KnowledgeGapMark.objects.create(
        institution=a.institution,
        conversation=conv,
        month=MONTH,
        cohort_month=MONTH,
        observation_days=7,
        taxonomy_version=2,
        category="deadlines",
        retention_scope=KnowledgeGapRetentionScope.objects.get(
            institution=a.institution, month=MONTH, cohort_month=MONTH
        ),
    )
    # One world has private marks/diagnostics, the other zero traffic; public
    # operational history authorizes both. The diagnostic is not an oracle.
    first, second = publish(a, "T"), publish(b, "T")
    assert first is not None and second is not None
    assert first.release.protected_cells == [0, 0, 60, 0, 0]
    assert second.release.protected_cells == [0] * 5


def test_old_observation_window_withheld_without_rewriting(institution_env, enabled):
    a, _ = institution_env
    old = candidate()
    old["observation_days"] = 5
    snapshot = seed(
        a,
        MONTH,
        "H",
        [1000, 1000, 1000],
        p.profile_from_dict(old, historical=True),
        legacy=True,
    )
    original = snapshot.payload.copy()
    response = a.api.get("/api/institution/analytics/cohorts/", {"month": "2026-10"})
    assert response.status_code == 200
    assert (
        response.data["utilization"]["conversations_started"]["state"]
        == "withheld_by_policy"
    )
    snapshot.refresh_from_db()
    assert snapshot.payload == original
    assert snapshot.release.profile["observation_days"] == 5


def test_legacy_withheld_f_snapshots_do_not_select_current_quarter(
    institution_env, enabled, monkeypatch
):
    a, _ = institution_env
    for month in reporting.quarter_months(MONTH):
        seed(a, month, "H", [210, 0, 0], legacy=True)
        old = seed(a, month, "F", [10, 30], legacy=True)
        assert old.payload == {"state": "insufficient_protected_evidence"}
    monkeypatch.setattr(
        privacy, "discrete_laplace", Mock(side_effect=AssertionError("redraw"))
    )
    result = reporting.quarterly_payload(
        institution_id=a.institution.pk, start=MONTH, family="F"
    )
    assert result["state"] == "interval"
    assert result["width_bp"] > 1500
    assert result["coverage_scope"] == "conditional_on_publication"
    assert AnalyticsCohortRelease.objects.count() == 6
