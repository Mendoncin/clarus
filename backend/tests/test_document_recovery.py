from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import StringIO
from unittest.mock import patch

import pytest
from apps.documents import indexing, processing, recovery, tasks
from apps.documents.models import Document, DocumentFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import close_old_connections, connection, connections, transaction
from django.utils import timezone
from redis.exceptions import OutOfMemoryError

from .test_document_processing import assistant as assistant_fixture
from .test_document_processing import attach
from .test_document_processing import document as document_fixture
from .test_indexing import fake_embeddings as fake_embeddings_fixture

assistant = assistant_fixture
document = document_fixture
fake_embeddings = fake_embeddings_fixture

pytestmark = pytest.mark.django_db(transaction=True)
POLICY = recovery.Policy()


def age():
    return timezone.now() - timedelta(hours=1)


def old_pending(document):
    source = attach(document)
    DocumentFile.objects.filter(pk=source.pk).update(created_at=age())
    Document.objects.filter(pk=document.pk).update(updated_at=age())
    return source


def expire(document):
    Document.objects.filter(pk=document.pk).update(recovery_due_at=age())
    document.refresh_from_db()


def test_rollback_then_commit_without_publication(document):
    old_pending(document)
    with transaction.atomic():
        assert recovery._stage(document.pk, document.institution_id, POLICY)
        transaction.set_rollback(True)
    document.refresh_from_db()
    assert document.processing_generation == document.recovery_count == 0
    assert document.recovery_task_id is None

    assert recovery._stage(document.pk, document.institution_id, POLICY)
    document.refresh_from_db()
    assert document.recovery_task_id is not None
    assert (document.processing_generation, document.recovery_count) == (0, 1)
    with patch.object(tasks.process_document, "apply_async") as publish:
        assert recovery.run(POLICY)["published"] == 1
    assert publish.call_args.kwargs["task_id"] == str(document.recovery_task_id)
    assert publish.call_args.kwargs["args"][:3] == (
        document.pk,
        document.file.pk,
        0,
    )


def test_failed_and_ambiguous_publication_reuse_the_same_identity(document, caplog):
    source = old_pending(document)
    calls = []

    def broker(**kwargs):
        assert not connection.in_atomic_block
        calls.append(kwargs["task_id"])
        if len(calls) == 1:
            raise OutOfMemoryError("credential-sentinel should stay out of events")
        if len(calls) == 2:
            raise SystemExit(91)

    with patch.object(tasks.process_document, "apply_async", side_effect=broker):
        assert recovery.run(POLICY)["publication_failed"] == 1
        document.refresh_from_db()
        assert document.recovery_publish_failures == document.recovery_count == 1
        assert document.recovery_due_at > timezone.now()
        expire(document)
        with pytest.raises(SystemExit):
            recovery.run(POLICY)
        document.refresh_from_db()
        assert document.recovery_lease is not None
        assert recovery.run(POLICY)["published"] == 0
        expire(document)
        assert recovery.run(POLICY)["published"] == 1
        assert recovery.run(POLICY)["published"] == 0

    assert len(calls) == 3 and len(set(calls)) == 1
    document.refresh_from_db()
    assert (document.processing_generation, document.recovery_count) == (0, 1)
    assert not processing._claim(document.pk, source.pk, 1, calls[-1])
    assert not processing._claim(document.pk, source.pk, 0, "wrong-id")
    assert processing._claim(document.pk, source.pk, 0, calls[-1])
    assert not processing._claim(document.pk, source.pk, 0, calls[-1])
    document.refresh_from_db()
    assert document.processing_attempt == 1 and document.recovery_task_id is None
    assert "credential-sentinel" not in caplog.text


def test_expired_lease_cannot_overwrite_new_ack(document):
    old_pending(document)
    recovery._stage(document.pk, document.institution_id, POLICY)
    stale = recovery._lease(document.pk, POLICY)
    expire(document)
    fresh = recovery._lease(document.pk, POLICY)
    assert stale.task_id == fresh.task_id and stale.lease != fresh.lease
    with patch.object(tasks.process_document, "apply_async") as publish:
        publish.side_effect = [None, ConnectionError("unavailable")]
        assert recovery._publish(fresh, POLICY)
        assert not recovery._publish(stale, POLICY)
    document.refresh_from_db()
    assert document.recovery_published and document.recovery_publish_failures == 0


def test_two_reconcilers_issue_one_generation_and_release_the_lock(document):
    old_pending(document)

    def cycle():
        close_old_connections()
        try:
            return recovery.run(POLICY)
        finally:
            connections.close_all()

    with patch.object(tasks.process_document, "apply_async") as publish:
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: cycle(), range(2)))
    assert sum(result["staged"] for result in results) == 1
    assert sum(result["published"] for result in results) == 1
    assert publish.call_count == 1
    document.refresh_from_db()
    assert (document.processing_generation, document.recovery_count) == (0, 1)


def test_skip_locked_contender_does_not_wait(document):
    old_pending(document)

    def contender():
        try:
            return recovery.run(POLICY)
        finally:
            connections.close_all()

    with transaction.atomic():
        Document.objects.select_for_update().get(pk=document.pk)
        with ThreadPoolExecutor(max_workers=1) as pool:
            assert pool.submit(contender).result(timeout=3)["staged"] == 0
    with patch.object(tasks.process_document, "apply_async"):
        assert recovery.run(POLICY)["staged"] == 1


def test_institution_limits_and_exhausted_intents(assistant, document):
    from apps.documents.models import Document
    from apps.institutions.models import Institution

    another = Document.objects.create(
        name="same", assistant=assistant, institution=assistant.institution
    )
    other = Institution.objects.create(name="other", slug="recovery-other")
    other_assistant = type(assistant).objects.create(name="other", institution=other)
    separate = Document.objects.create(
        name="different", assistant=other_assistant, institution=other
    )
    for item in (document, another, separate):
        old_pending(item)
    policy = recovery.Policy(max_recoveries=1, institution_limit=1)
    with patch.object(tasks.process_document, "apply_async"):
        result = recovery.run(policy)
        assert result["published"] == 2
        document.refresh_from_db()
        another.refresh_from_db()
        assert sorted([document.recovery_count, another.recovery_count]) == [0, 1]
        accepted, waiting = (
            (document, another) if document.recovery_count else (another, document)
        )
        expire(accepted)
        assert recovery.run(policy)["published"] == 1
    accepted.refresh_from_db()
    waiting.refresh_from_db()
    assert accepted.recovery_count == waiting.recovery_count == 1
    assert accepted.recovery_task_id is not None
    assert accepted.recovery_exhausted_at is not None


@pytest.mark.parametrize(
    "status",
    ["young", "legacy_ready", "processing", "terminal", "no_file", "missing_blob"],
)
def test_ineligible_states_only_report(document, status):
    changes = {}
    if status in {"young", "missing_blob"}:
        source = attach(document)
        if status == "missing_blob":
            source.file.delete(save=False)
            DocumentFile.objects.filter(pk=source.pk).update(created_at=age())
    if status != "young":
        changes["updated_at"] = age()
    if status == "legacy_ready":
        changes.update(status="ready", processed_text="Legacy text", processed_at=age())
    elif status in {"processing", "terminal"}:
        changes["status"] = "processing" if status == "processing" else "failed"
    Document.objects.filter(pk=document.pk).update(**changes)

    with patch.object(tasks.process_document, "apply_async") as produce:
        result = recovery.run(POLICY)
    assert result["stale_running"] == (1 if status == "processing" else 0)
    assert result["missing_source"] == (1 if status == "missing_blob" else 0)
    assert result["staged"] == 0
    produce.assert_not_called()
    document.refresh_from_db()
    assert document.recovery_task_id is None and document.processing_generation == 0


@pytest.mark.parametrize("original_first", [True, False])
def test_index_original_and_recovery_share_one_claim(
    document, fake_embeddings, original_first
):
    source = attach(document)
    with patch.object(tasks.index_document, "delay"):
        processing.process_document(document.pk, source.pk, 0)
    document.refresh_from_db()
    assert document.index_status == Document.IndexStatus.PENDING
    Document.objects.filter(pk=document.pk).update(index_since=age())
    with patch.object(tasks.index_document, "apply_async") as publish:
        assert recovery.run(POLICY)["published"] == 1
    args = publish.call_args.kwargs["args"]
    assert args == (document.pk, 1, 0)
    tasks.index_document.run(document.pk, 1, 1)
    tasks.index_document.run(document.pk, 0, 0)
    fake_embeddings.assert_not_called()
    deliveries = [None, publish.call_args.kwargs["task_id"]]
    if not original_first:
        deliveries.reverse()
    for delivery_id in deliveries:
        tasks.index_document.apply(args=args, task_id=delivery_id)
    assert fake_embeddings.call_count == document.chunks.count() == 1
    document.refresh_from_db()
    assert document.index_status == Document.IndexStatus.DONE
    assert document.recovery_task_id is None


@pytest.mark.parametrize("original_first", [True, False])
def test_delayed_delivery_survives_exhaustion(
    document, fake_embeddings, original_first
):
    source = old_pending(document)
    original = {"args": (document.pk, source.pk, 0)}
    deliveries = []
    policy = recovery.Policy(max_recoveries=2)
    with (
        patch.object(
            tasks.process_document,
            "apply_async",
            side_effect=lambda **kw: deliveries.append(kw),
        ),
        patch.object(recovery, "report") as report,
    ):
        for _ in range(policy.max_recoveries):
            assert recovery.run(policy)["published"] == 1
            expire(document)
        assert recovery.run(policy, dry_run=True)["newly_exhausted"] == 0
        assert recovery.run(policy)["newly_exhausted"] == 1
        assert recovery.run(policy)["newly_exhausted"] == 0
        assert recovery.run(policy)["published"] == 0
    document.refresh_from_db()
    assert document.recovery_count == 2
    assert document.recovery_exhausted_at is not None
    assert document.recovery_published
    assert deliveries[0] == deliveries[1]
    assert str(document.recovery_task_id) == deliveries[0]["task_id"]
    assert (
        sum(
            call.kwargs.get("code") == "recovery_exhausted"
            for call in report.call_args_list
        )
        == 1
    )
    order = [original, *deliveries] if original_first else [*deliveries, original]
    for delivery in order:
        tasks.process_document.apply(
            args=delivery["args"], task_id=delivery.get("task_id"), throw=True
        )
    document.refresh_from_db()
    assert document.status == Document.Status.READY
    assert document.processing_attempt == document.chunks.count() == 1
    assert document.recovery_count == 2 and document.recovery_exhausted_at is None


def test_running_claim_accepts_only_its_own_retry_or_redelivery(document):
    source = old_pending(document)
    with patch.object(tasks.process_document, "apply_async"):
        recovery.run(POLICY)
    document.refresh_from_db()
    key = (document.pk, source.pk, document.processing_generation)
    delivery_id = str(document.recovery_task_id)
    assert processing._claim(*key, delivery_id, task_id=delivery_id)
    assert not processing._claim(*key, delivery_id, task_id=delivery_id)
    assert not processing._claim(*key, task_id="original", retry_delivery=True)
    _, attempt = processing._claim(
        *key, delivery_id, task_id=delivery_id, retry_delivery=True
    )
    assert attempt == 2
    assert not processing._finalize(*key, 1, "Obsolete")
    with patch.object(tasks.index_document, "delay"):
        assert processing._finalize(*key, attempt, "Current")


def test_two_reconcilers_and_workers_at_the_cap(document, fake_embeddings):
    source = old_pending(document)
    policy = recovery.Policy(max_recoveries=1)
    with patch.object(tasks.process_document, "apply_async") as publish:
        assert recovery.run(policy)["published"] == 1
    recovered = publish.call_args.kwargs
    expire(document)

    def cycle(_):
        close_old_connections()
        try:
            return recovery.run(policy)
        finally:
            connections.close_all()

    def work(delivery):
        close_old_connections()
        try:
            tasks.process_document.apply(
                args=delivery["args"], task_id=delivery.get("task_id"), throw=True
            )
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        cycles = list(pool.map(cycle, range(2)))
        document.refresh_from_db()
        assert sum(result["newly_exhausted"] for result in cycles) == 1
        assert sum(result["published"] for result in cycles) == 0
        assert document.recovery_exhausted_at
        list(pool.map(work, [recovered, {"args": (document.pk, source.pk, 0)}]))
    document.refresh_from_db()
    assert document.status == Document.Status.READY
    assert document.recovery_count == document.processing_attempt == 1
    assert document.chunks.count() == fake_embeddings.call_count == 1


def test_previous_delivery_can_claim_while_broker_republication_fails(
    document, fake_embeddings
):
    old_pending(document)
    with patch.object(tasks.process_document, "apply_async") as publish:
        assert recovery.run(POLICY)["published"] == 1
    delivery = publish.call_args.kwargs
    expire(document)
    with patch.object(
        tasks.process_document, "apply_async", side_effect=ConnectionError("offline")
    ):
        assert recovery.run(POLICY)["publication_failed"] == 1
    document.refresh_from_db()
    assert str(document.recovery_task_id) == delivery["task_id"]
    assert document.recovery_count == 2 and not document.recovery_published
    tasks.process_document.apply(args=delivery["args"], task_id=delivery["task_id"])
    document.refresh_from_db()
    assert document.status == Document.Status.READY
    assert document.processing_attempt == document.chunks.count() == 1


def test_dry_run_and_bad_configuration(document):
    old_pending(document)
    output = StringIO()
    with patch.object(tasks.process_document, "apply_async") as publish:
        call_command("reconcile_jobs", "--dry-run", stdout=output)
    assert '"eligible": 1' in output.getvalue()
    publish.assert_not_called()
    document.refresh_from_db()
    assert document.recovery_count == 0
    with pytest.raises(CommandError, match="alert_seconds"):
        call_command("reconcile_jobs", "--pending-seconds", "1000")


def test_native_index_redelivery_can_finish_without_stale_writes(document, monkeypatch):
    source = attach(document)
    with patch.object(tasks.index_document, "delay"):
        processing.process_document(document.pk, source.pk, 0)

    retried = False

    def vectors(texts):
        nonlocal retried
        if not retried:
            retried = True
            indexing.index_document(document.pk, 1, revision=0, redelivered=True)
            return [[0.0, 1.0] + [0.0] * 1534 for _ in texts]
        return [[1.0] + [0.0] * 1535 for _ in texts]

    monkeypatch.setattr(indexing, "embed_texts", vectors)
    indexing.index_document(document.pk, 1, revision=0)
    document.refresh_from_db()
    assert document.index_status == Document.IndexStatus.DONE
    assert document.recovery_count == 1
    assert document.index_claim_token is None
    assert document.chunks.get().embedding[0] == 1
