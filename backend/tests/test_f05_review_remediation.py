"""Independent-review regressions; synthetic worlds, real PostgreSQL lifecycle."""

import json
from datetime import UTC, date, datetime, timedelta

import pytest
from apps.conversations.knowledge_gap_coverage import record_transition
from apps.conversations.knowledge_gaps import capture
from apps.conversations.models import (
    KnowledgeGapCaptureEpoch,
    KnowledgeGapMark,
    KnowledgeGapRetentionScope,
)
from apps.institutions import cohort_reporting as reporting
from apps.institutions.models import AnalyticsCohortRelease
from apps.institutions.monthly import cleanup_marks

from .test_cohort_inputs import conversation, message
from .test_f05_retention import QUESTION, add_mark, mark_scope
from .test_f05_retention import enabled as enabled
from .test_f05_retention import institution_env as institution_env
from .test_f05_retention import pilot as pilot

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.mark.parametrize("extra_outside_w", [False, True], ids=["world_a", "world_b"])
def test_r1_three_cohorts_null_scope_noninterference(
    pilot, extra_outside_w, record_property
):
    tenant, clock = pilot
    from apps.conversations import knowledge_gap_domains as domains
    from apps.institutions.cohort_contributions import cohort_inputs

    october = add_mark(
        tenant,
        clock,
        datetime(2026, 10, 31, tzinfo=UTC),
        datetime(2026, 11, 1, tzinfo=UTC),
    )
    november = add_mark(
        tenant,
        clock,
        datetime(2026, 11, 1, tzinfo=UTC),
        datetime(2026, 11, 2, tzinfo=UTC),
    )
    long = conversation(tenant)
    message(long, datetime(2026, 10, 1, tzinfo=UTC))
    trace = []
    outcomes = []
    for index, month in enumerate(
        (date(2026, 10, 1), date(2026, 11, 1), date(2026, 12, 1))
    ):
        publish_at = (
            datetime(2026, 11, 9, tzinfo=UTC),
            datetime(2026, 12, 9, tzinfo=UTC),
            datetime(2027, 1, 9, tzinfo=UTC),
        )[index]
        if index == 1:
            december = add_mark(
                tenant,
                clock,
                datetime(2026, 12, 1, tzinfo=UTC),
                datetime(2026, 12, 2, tzinfo=UTC),
            )
        clock[0] = publish_at - timedelta(days=1)
        record_transition(workers_quiesced=True, certify_previous=True)
        clock[0] = publish_at
        mark = (october, november, december if index == 2 else november)[index]
        before = mark_scope(mark).deadline
        cleanup_marks(now=clock[0])
        pre_noise_t = cohort_inputs(
            institution_id=tenant.institution.pk,
            month=month,
            observation_days=7,
            domains=domains.DOMAIN_POLICIES,
        )["T"]
        snapshot = reporting.publish_family(
            institution_id=tenant.institution.pk, month=month, family="T", now=clock[0]
        )
        assert snapshot is not None
        null = KnowledgeGapRetentionScope.objects.filter(
            institution=tenant.institution, month=mark.month, cohort_month__isnull=True
        ).first()
        row = dict(
            world="B" if extra_outside_w else "A",
            event_month=str(mark.month),
            consuming_cohort=str(month),
            eligible_in_w=True,
            retention_owned_from=KnowledgeGapCaptureEpoch.objects.get(
                taxonomy_version=2
            ).retention_owned_from.isoformat(),
            null_scope_deadline=null.deadline.isoformat() if null else None,
            consumer_deadline_before_cleanup=before.isoformat(),
            consumer_deadline_after=mark_scope(mark).deadline.isoformat(),
            cleanup_time=clock[0].isoformat(),
            required_mark_survived=KnowledgeGapMark.objects.filter(pk=mark.pk).exists(),
            pre_noise_t=pre_noise_t,
            protected_input=list(snapshot.release.protected_cells),
            release_id=snapshot.release_id,
            charge_ratio=snapshot.release.charge_ratio,
            charged_releases=AnalyticsCohortRelease.objects.filter(
                institution=tenant.institution
            ).count(),
        )
        trace.append(row)
        assert pre_noise_t == snapshot.release.protected_cells
        outcomes.append(
            (row["required_mark_survived"], snapshot.release.protected_cells)
        )
        record_property("r1_trace", json.dumps(trace))
        if extra_outside_w and index < 2:
            clock[0] = publish_at + timedelta(days=1)
            response = message(long, clock[0], role="assistant", fallback=True)
            capture(conversation=long, question=QUESTION, response=response)
            null = KnowledgeGapRetentionScope.objects.filter(
                institution=tenant.institution,
                month=response.created_at.date().replace(day=1),
                cohort_month__isnull=True,
            ).first()
            row["outside_w_capture"] = dict(
                event_at=clock[0].isoformat(),
                observation_window_eligible=False,
                null_scope_deadline=null.deadline.isoformat() if null else None,
                mark_created=KnowledgeGapMark.objects.filter(
                    conversation=long, month=response.created_at.date().replace(day=1)
                ).exists(),
            )
            assert null is None
            assert not row["outside_w_capture"]["mark_created"]
    record_property("r1_trace", json.dumps(trace))
    assert outcomes == [(True, [0, 0, 60, 0, 0])] * 3, json.dumps(trace)


@pytest.mark.parametrize("has_mark", [False, True])
def test_r1_expired_independently_prepared_scope_blocks_without_private_oracle(
    pilot, monkeypatch, has_mark
):
    from unittest.mock import Mock

    from apps.conversations.knowledge_gap_retention import mark_deadline
    from apps.conversations.models import KnowledgeGapCoverageFailure
    from apps.institutions.models import AnalyticsCohortSnapshot
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    tenant, clock = pilot
    month = date(2026, 10, 1)
    if has_mark:
        add_mark(
            tenant,
            clock,
            datetime(2026, 10, 1, tzinfo=UTC),
            datetime(2026, 10, 2, tzinfo=UTC),
        )
    clock[0] = datetime(2026, 11, 8, tzinfo=UTC)
    record_transition(workers_quiesced=True, certify_previous=True)
    # Trusted operational shortening, applied identically with/without data.
    # This is not reconstructed from a surviving mark or private diagnostic.
    mark_deadline(
        institution_id=tenant.institution.pk,
        month=month,
        cohort_month=month,
        published_at=datetime(2026, 10, 6, tzinfo=UTC),
    )
    clock[0] = datetime(2026, 11, 9, tzinfo=UTC)
    cleanup_marks(now=clock[0])
    assert not KnowledgeGapMark.objects.exists()
    before = tenant.api.get("/api/institution/analytics/", {"month": "2026-10"})
    assert before.status_code == 200
    KnowledgeGapCoverageFailure.objects.get_or_create(
        institution=tenant.institution, month=month, taxonomy_version=2
    )
    sample = Mock(
        side_effect=AssertionError("integrity rejection must precede sampling")
    )
    monkeypatch.setattr(reporting.mechanism, "protect_vector", sample)
    assert (
        reporting.publish_family(
            institution_id=tenant.institution.pk, month=month, family="T", now=clock[0]
        )
        is None
    )
    sample.assert_not_called()
    assert not AnalyticsCohortRelease.objects.exists()
    assert not AnalyticsCohortSnapshot.objects.exists()
    assert (
        reporting.thematic_period_state(
            institution_id=tenant.institution.pk, month=month, now=clock[0]
        )
        == "withheld_by_policy"
    )
    with CaptureQueriesContext(connection) as queries:
        after = tenant.api.get("/api/institution/analytics/", {"month": "2026-10"})
        head = tenant.api.head("/api/institution/analytics/", {"month": "2026-10"})
    assert after.status_code == head.status_code == 200
    assert before.data == after.data == head.data
    assert not any(
        q["sql"].lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))
        for q in queries
    )


def test_r1_legacy_null_limit_only_owns_preboundary_consumers(pilot):
    from apps.conversations.knowledge_gap_retention import mark_deadline

    tenant, clock = pilot
    event = date(2026, 9, 1)
    deadline = datetime(2026, 9, 2, tzinfo=UTC)
    historical = KnowledgeGapRetentionScope.objects.create(
        institution=tenant.institution, month=event, deadline=deadline
    )
    assert (
        mark_deadline(
            institution_id=tenant.institution.pk,
            month=event,
            cohort_month=date(2026, 8, 1),
        )
        == deadline
    )
    assert (
        mark_deadline(
            institution_id=tenant.institution.pk, month=event, cohort_month=event
        )
        > deadline
    )
    historical.refresh_from_db()
    assert historical.deadline == deadline


def test_r1_persisted_legacy_null_cleanup_cannot_delete_later_consumer(pilot):
    from apps.conversations.knowledge_gap_retention import mark_deadline

    tenant, clock = pilot
    add_mark(
        tenant,
        clock,
        datetime(2026, 10, 31, tzinfo=UTC),
        datetime(2026, 11, 1, tzinfo=UTC),
    )
    required = add_mark(
        tenant,
        clock,
        datetime(2026, 11, 1, tzinfo=UTC),
        datetime(2026, 11, 2, tzinfo=UTC),
    )
    clock[0] = datetime(2026, 11, 8, tzinfo=UTC)
    record_transition(workers_quiesced=True, certify_previous=True)
    clock[0] = datetime(2026, 11, 9, tzinfo=UTC)
    assert reporting.publish_family(
        institution_id=tenant.institution.pk,
        month=date(2026, 10, 1),
        family="T",
        now=clock[0],
    )
    # Persisted compatibility data, NOT new capture. Reuse real NULL retention
    # service to model the old out-of-window row that must remain cleanup-only.
    null_deadline = mark_deadline(
        institution_id=tenant.institution.pk, month=date(2026, 11, 1)
    )
    legacy = KnowledgeGapMark.objects.create(
        institution=tenant.institution,
        conversation=conversation(tenant),
        month=date(2026, 11, 1),
        taxonomy_version=2,
        category="deadlines",
    )
    assert null_deadline == datetime(2026, 12, 9, tzinfo=UTC)
    clock[0] = datetime(2026, 12, 8, tzinfo=UTC)
    record_transition(workers_quiesced=True, certify_previous=True)
    clock[0] = null_deadline
    cleanup_marks(now=clock[0])
    assert not KnowledgeGapMark.objects.filter(pk=legacy.pk).exists()
    assert KnowledgeGapMark.objects.filter(pk=required.pk).exists()
    result = reporting.publish_family(
        institution_id=tenant.institution.pk,
        month=date(2026, 11, 1),
        family="T",
        now=clock[0],
    )
    assert result.release.protected_cells == [0, 0, 60, 0, 0]


def test_r1_preparation_is_strictly_before_cohort_and_cannot_upgrade_old_scope(pilot):
    from apps.conversations.knowledge_gap_retention import prepare_cohort_retention

    tenant, clock = pilot
    month = date(2030, 10, 1)
    historical = KnowledgeGapRetentionScope.objects.create(
        institution=tenant.institution,
        month=month,
        cohort_month=month,
        deadline=datetime(2030, 11, 2, tzinfo=UTC),
    )
    with pytest.raises(ValueError, match="retroactively certify"):
        prepare_cohort_retention(
            institution_id=tenant.institution.pk, cohort_month=month
        )
    historical.refresh_from_db()
    assert historical.prepared_at is None and historical.deadline == datetime(
        2030, 11, 2, tzinfo=UTC
    )
    assert (
        reporting.thematic_period_state(
            institution_id=tenant.institution.pk,
            month=month,
            now=datetime(2030, 10, 15, tzinfo=UTC),
        )
        == "withheld_by_policy"
    )
    clock[0] = datetime(2030, 12, 1, tzinfo=UTC)
    for instant in (clock[0], clock[0] + timedelta(microseconds=1)):
        clock[0] = instant
        with pytest.raises(ValueError, match="prospectively"):
            prepare_cohort_retention(
                institution_id=tenant.institution.pk, cohort_month=date(2030, 12, 1)
            )


def test_r1_preboundary_data_never_receives_retroactive_integrity(pilot, monkeypatch):
    from unittest.mock import Mock

    tenant, clock = pilot
    mark = add_mark(
        tenant,
        clock,
        datetime(2026, 10, 1, tzinfo=UTC),
        datetime(2026, 10, 2, tzinfo=UTC),
    )
    KnowledgeGapCaptureEpoch.objects.filter(taxonomy_version=2).update(
        retention_integrity_from=datetime(2026, 10, 15, tzinfo=UTC)
    )
    clock[0] = datetime(2026, 11, 8, tzinfo=UTC)
    record_transition(workers_quiesced=True, certify_previous=True)
    clock[0] = datetime(2026, 11, 9, tzinfo=UTC)
    mark.delete()  # Already lost; no attempt to recreate it or inspect its existence.
    sample = Mock(side_effect=AssertionError("untrusted historical data sampled"))
    monkeypatch.setattr(reporting.mechanism, "protect_vector", sample)
    for _ in range(2):
        assert (
            reporting.publish_family(
                institution_id=tenant.institution.pk,
                month=date(2026, 10, 1),
                family="T",
                now=clock[0],
            )
            is None
        )
    sample.assert_not_called()
    assert not AnalyticsCohortRelease.objects.exists()


@pytest.mark.parametrize("mismatch", ["domain", "retention_protocol"])
def test_r4_real_capture_digest_mismatch_never_calls_classifier(
    pilot, monkeypatch, mismatch
):
    from unittest.mock import Mock

    from apps.conversations import knowledge_gap_domains as domains
    from apps.conversations.models import KnowledgeGapCaptureInterval
    from apps.institutions.cohort_contributions import cohort_inputs

    tenant, clock = pilot
    clock[0] = datetime(2026, 10, 2, tzinfo=UTC)
    conv = conversation(tenant)
    message(conv, datetime(2026, 10, 1, tzinfo=UTC))
    response = message(conv, clock[0], role="assistant", fallback=True)
    before = list(KnowledgeGapCaptureInterval.objects.order_by("pk").values())
    classifier = Mock(side_effect=AssertionError("preclassification gate bypassed"))
    monkeypatch.setattr("apps.conversations.knowledge_gaps.classify", classifier)
    from dataclasses import replace

    if mismatch == "domain":
        monkeypatch.setattr(
            domains,
            "DOMAIN_POLICIES",
            tuple(
                replace(p, subjects=(*p.subjects, "outro serviço sintético"))
                for p in domains.DOMAIN_POLICIES
            ),
        )
    else:
        from apps.conversations import knowledge_gap_configuration as configuration

        semantic_before = configuration.classifier_digest()
        monkeypatch.setattr(
            configuration, "RETENTION_PROTOCOL_VERSION", "obsolete-null-inheritance"
        )
        assert configuration.classifier_digest() == semantic_before
    capture(conversation=conv, question=QUESTION, response=response)
    classifier.assert_not_called()
    assert not KnowledgeGapMark.objects.exists()
    assert before == list(KnowledgeGapCaptureInterval.objects.order_by("pk").values())
    assert (
        cohort_inputs(
            institution_id=tenant.institution.pk,
            month=date(2026, 10, 1),
            observation_days=7,
            domains=domains.DOMAIN_POLICIES,
        )["T"]
        == [0] * 5
    )


def test_r4_persisted_stricter_deadline_retries_cleanup_and_no_revival(pilot):
    from apps.conversations.knowledge_gap_retention import mark_deadline

    from .test_document_processing_concurrency import _join, _start

    tenant, clock = pilot
    month = date(2026, 10, 1)
    mark = add_mark(
        tenant,
        clock,
        datetime(2026, 10, 1, tzinfo=UTC),
        datetime(2026, 10, 2, tzinfo=UTC),
    )
    deadline = mark_deadline(
        institution_id=tenant.institution.pk,
        month=month,
        cohort_month=month,
        published_at=clock[0],
    )

    def retry():
        return mark_deadline(
            institution_id=tenant.institution.pk, month=month, cohort_month=month
        )

    assert retry() == deadline
    assert [_join(w) for w in [_start(retry), _start(retry)]] == [deadline, deadline]
    clock[0] = deadline
    cleanup_marks(now=clock[0])
    assert not KnowledgeGapMark.objects.filter(pk=mark.pk).exists()
    capture(
        conversation=mark.conversation,
        question=QUESTION,
        response=mark.conversation.messages.get(role="assistant"),
    )
    assert not KnowledgeGapMark.objects.exists()
    assert retry() == deadline


@pytest.mark.parametrize(
    "change",
    [
        "technical_revision",
        "domain_digest",
        "revocation",
        "unknown_evidence",
        "classifier",
    ],
)
def test_r2_restrictive_historical_compatibility_pending_product_policy(
    pilot, settings, monkeypatch, change
):
    from dataclasses import replace
    from unittest.mock import Mock

    from apps.conversations import knowledge_gap_domains as domains
    from apps.conversations import knowledge_gaps as rules
    from apps.institutions.models import AnalyticsCohortSnapshot
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    tenant, clock = pilot
    month = date(2026, 10, 1)
    add_mark(
        tenant,
        clock,
        datetime(2026, 10, 1, tzinfo=UTC),
        datetime(2026, 10, 2, tzinfo=UTC),
    )
    clock[0] = datetime(2026, 11, 8, tzinfo=UTC)
    record_transition(workers_quiesced=True, certify_previous=True)
    clock[0] = datetime(2026, 11, 9, tzinfo=UTC)
    assert reporting.publish_family(
        institution_id=tenant.institution.pk, month=month, family="T", now=clock[0]
    )
    assert reporting.read_family(
        institution_id=tenant.institution.pk, month=month, family="T"
    )
    if change == "technical_revision":
        settings.CLARUS_KNOWLEDGE_CAPTURE_REVISION = "new-technical-deployment"
    elif change == "classifier":
        monkeypatch.setattr(
            rules,
            "NORMALIZATION_SPEC",
            {**rules.NORMALIZATION_SPEC, "version": "incompatible-v2"},
        )
    else:
        policy = domains.DOMAIN_POLICIES[0]
        updates = {
            "domain_digest": dict(
                subjects=(*policy.subjects, "outro serviço sintético")
            ),
            "revocation": dict(publication_approved=False),
            "unknown_evidence": dict(evidence_json=""),
        }[change]
        monkeypatch.setattr(domains, "DOMAIN_POLICIES", (replace(policy, **updates),))
    clock[0] = datetime(2026, 11, 10, tzinfo=UTC)
    record_transition(workers_quiesced=True, certify_previous=True)
    models = (AnalyticsCohortRelease, AnalyticsCohortSnapshot)
    before = [list(m.objects.order_by("pk").values()) for m in models]
    sample = Mock(side_effect=AssertionError("historical read sampled"))
    writer = Mock(side_effect=AssertionError("historical read published"))
    monkeypatch.setattr(reporting.mechanism, "protect_vector", sample)
    monkeypatch.setattr(reporting, "publish_family", writer)
    with CaptureQueriesContext(connection) as queries:
        # R2 limitation deliberately preserved: even technical revision fails
        # closed until the owner approves a historical compatibility contract.
        assert (
            reporting.read_family(
                institution_id=tenant.institution.pk, month=month, family="T"
            )
            is None
        )
        for method in ("get", "head"):
            response = getattr(tenant.api, method)(
                "/api/institution/analytics/", {"month": "2026-10"}
            )
            assert response.status_code == 200
    assert before == [list(m.objects.order_by("pk").values()) for m in models]
    assert not any(
        q["sql"].lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))
        for q in queries
    )
    sample.assert_not_called()
    writer.assert_not_called()


def test_r4_application_monotonicity_independent_of_database_guard(pilot):
    from apps.conversations.knowledge_gap_retention import mark_deadline

    from .analytics_db_owner import owner_maintenance

    tenant, clock = pilot
    clock[0] = datetime(2026, 10, 1, tzinfo=UTC)
    month = date(2026, 10, 1)
    deadline = mark_deadline(
        institution_id=tenant.institution.pk,
        month=month,
        cohort_month=month,
        published_at=clock[0],
    )
    # Explicit DBA exception only in test_* schema. Other DB protections stay on;
    # prove the application check itself, separately from trigger rejection.
    with owner_maintenance(trigger="kg_retention_monotonic"):
        assert (
            mark_deadline(
                institution_id=tenant.institution.pk, month=month, cohort_month=month
            )
            == deadline
        )
        assert (
            KnowledgeGapRetentionScope.objects.get(
                institution=tenant.institution, month=month, cohort_month=month
            ).deadline
            == deadline
        )
