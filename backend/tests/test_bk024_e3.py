import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from io import StringIO
from pathlib import Path
from threading import Thread
from unittest.mock import patch
from uuid import uuid4

import pytest
from apps.documents import processing, recovery, tasks
from apps.documents.models import Document, DocumentFile, StorageCleanup
from apps.documents.s3_storage import PrivateDocumentStorage, StorageUnavailable
from apps.institutions.models import Institution
from config import readiness
from config.settings.document_storage import document_storages
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.db import connections, transaction
from django.utils import timezone

from .test_bk024_p5_storage import BUCKET, PAYLOAD, due, send, storage_env
from .test_bk024_p5_storage import age as remote_age
from .test_bk024_p5_storage import no_broker as no_broker
from .test_bk024_p5_storage import remote as remote
from .test_document_recovery import POLICY, age, expire, old_pending
from .test_documents_api import tenants as tenants

db = pytest.mark.django_db(transaction=True)


@pytest.mark.parametrize(
    "host",
    [
        "127.1",
        "0x7f.1",
        "0x7f000001",
        "2130706433",
        "127.0.0.1",
        "[::1]",
        "[::1]other",
        "a..org",
        "-a.org",
        "a.org:",
        "a.org?",
        "a.org#",
        "a.0x01",
    ],
)
def test_invalid_endpoint(host):
    with pytest.raises(ImproperlyConfigured):
        document_storages(
            {}, production=True, env=storage_env(CLARUS_S3_ENDPOINT="https://" + host)
        )


@pytest.mark.parametrize(
    "env,prod",
    [
        ({}, True),
        ({"CLARUS_DOCUMENT_STORAGE": "filesystem"}, True),
        ({"CLARUS_S3_REGION": "us-east-1"}, False),
    ],
)
def test_incompatible_profile(env, prod):
    with pytest.raises(ImproperlyConfigured):
        document_storages({}, production=prod, env=env)


def test_protocol_matrix(monkeypatch):
    monkeypatch.setenv("AWS_CONFIG_FILE", "/dev/null")
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", "/dev/null")
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def reply(self):
            seen.append(self.command)
            self.send_response(status)
            self.send_header("Content-Length", "0")
            self.end_headers()

        do_PUT = do_GET = do_HEAD = do_DELETE = reply

        def log_message(self, *args):
            pass

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            env = storage_env(
                CLARUS_S3_ENDPOINT=f"http://127.0.0.1:{server.server_port}"
            )
            store = PrivateDocumentStorage(
                **document_storages({}, env=env)["document_objects"]["OPTIONS"]
            )
            for status in (301, 302, 307, 308, 400, 403, 404, 503):
                for op in ("put", "get", "head", "delete"):
                    seen.clear()
                    if op == "put" and status == 503:
                        assert store._request("put_object", "synthetic") is None
                    else:
                        with pytest.raises(StorageUnavailable) as failure:
                            store._request(op + "_object", "synthetic")
                        assert "synthetic" not in str(failure.value)
                    assert seen == (
                        [op.upper(), "GET"]
                        if status == 404 and op == "head"
                        else [op.upper()]
                    )
        finally:
            server.shutdown()
            worker.join()


def _recovery_cycle():
    try:
        return recovery.run(POLICY)
    finally:
        connections.close_all()


def _slot_identities(documents):
    identities = {}
    for doc in documents:
        doc.refresh_from_db()
        identities[doc.pk] = (doc.recovery_task_id, doc.processing_generation)
    return identities


def _assert_slot_invariants(identities, publish):
    documents = list(Document.objects.exclude(recovery_kind="").select_related("file"))
    assert {doc.pk for doc in documents} == identities.keys()
    occupied = Counter(
        doc.institution_id
        for doc in documents
        if not doc.recovery_exhausted_at
        and (not doc.source_block or doc.recovery_dispatched)
    )
    assert all(count <= POLICY.institution_limit for count in occupied.values())
    calls = {call.kwargs["args"][0]: call.kwargs for call in publish.call_args_list}
    assert len(calls) == publish.call_count
    assert calls.keys() == {doc.pk for doc in documents if doc.recovery_published}
    assert len({identity[0] for identity in identities.values()}) == len(identities)
    for doc in documents:
        assert doc.recovery_task_id is not None
        assert (doc.recovery_task_id, doc.processing_generation) == identities[doc.pk]
        assert doc.recovery_count == 1
        assert doc.recovery_publish_failures == 0
        assert doc.recovery_exhausted_at is None
        assert doc.recovery_dispatched == doc.recovery_published
        if doc.recovery_published:
            assert calls[doc.pk]["task_id"] == str(doc.recovery_task_id)
            assert calls[doc.pk]["args"] == (
                doc.pk,
                doc.file.pk,
                doc.processing_generation,
                str(doc.recovery_task_id),
            )


@db
@pytest.mark.parametrize("s3", [True, False])
def test_slots(tenants, s3, request, no_broker):
    a, b = tenants
    if s3:
        store = request.getfixturevalue("remote")
    while len(a.documents) < 6:
        a.documents.append(
            Document.objects.create(
                institution=a.institution, assistant=a.assistants[0], name="e3"
            )
        )
    for tenant, index in [(a, i) for i in range(6)] + [(b, 0)]:
        doc = tenant.documents[index]
        if s3:
            assert send(tenant, index).status_code == 201
            src = DocumentFile.objects.get(document=doc)
            remote_age(src)
        else:
            src = old_pending(doc)
        if tenant is a and index < 5:
            assert recovery._stage(doc.pk, a.institution.pk, POLICY)
            if s3:
                store._client.delete_object(Bucket=BUCKET, Key=src.file.name)
            else:
                Path(src.file.path).unlink()

    with patch.object(tasks.process_document, "apply_async") as publish:
        assert recovery.run(POLICY)["published"] == 2
        assert Document.objects.filter(source_block="file_missing").count() == 5
        assert {c.kwargs["args"][0] for c in publish.call_args_list} == {
            a.documents[5].pk,
            b.documents[0].pk,
        }
        identities = _slot_identities([*a.documents, b.documents[0]])
        _assert_slot_invariants(identities, publish)
        for doc in a.documents[:5]:
            expire(doc)
            src = doc.file
            if s3:
                store._client.put_object(
                    Bucket=BUCKET,
                    Key=src.file.name,
                    Body=PAYLOAD,
                    Metadata={
                        "clarus-owner": src.storage_token.hex,
                        "clarus-sha256": src.storage_sha256,
                    },
                )
            else:
                Path(src.file.path).write_bytes(b"Hello\r\n world")
        if not s3:
            with ThreadPoolExecutor(2) as pool:
                results = [pool.submit(_recovery_cycle) for _ in range(2)]
                for result in results:
                    assert result.result()["internal_errors"] == 0

        # Contention can defer an unpublished intent to a later cycle. Check
        # safety now, then make it due before the progress check. Capacity
        # deferrals keep their own deadline.
        _assert_slot_invariants(identities, publish)
        Document.objects.filter(
            pk__in=identities,
            recovery_published=False,
        ).exclude(source_block="capacity").update(recovery_due_at=age())
        recovery.run(POLICY)
        _assert_slot_invariants(identities, publish)
        active = Document.objects.filter(
            institution=a.institution, source_block="", recovery_published=True
        )
        assert active.count() == 5
        assert publish.call_count == 6
        excess = Document.objects.filter(
            institution=a.institution, recovery_published=False
        ).get()
        assert excess.source_block == "capacity"
        assert excess.recovery_lease is None
        assert excess.source_absent_since is None
        assert not excess.recovery_dispatched
        for doc in active.exclude(pk=a.documents[5].pk):
            assert doc.source_absent_since is None
            args = (
                doc.pk,
                doc.file.pk,
                doc.processing_generation,
                str(doc.recovery_task_id),
            )
            assert not processing._claim(*args, task_id="stale")
            assert processing._claim(*args)
            assert not processing._claim(*args)


@db
def test_slots_institution_lock_contention(tenants, no_broker, monkeypatch):
    a, b = tenants
    now = timezone.now()
    monkeypatch.setattr(timezone, "now", lambda: now)
    while len(a.documents) < 6:
        a.documents.append(
            Document.objects.create(
                institution=a.institution, assistant=a.assistants[0], name="e3-lock"
            )
        )
    for doc in [*a.documents, b.documents[0]]:
        old_pending(doc)
    reserved = [*a.documents[:5], b.documents[0]]
    for doc in reserved:
        assert recovery._stage(doc.pk, doc.institution_id, POLICY)
    identities = _slot_identities(reserved)
    pending = Document.objects.filter(pk__in=[doc.pk for doc in a.documents[:5]])
    excess = a.documents[5]

    with patch.object(tasks.process_document, "apply_async") as publish:
        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                Institution.objects.select_for_update(no_key=True).get(
                    pk=a.institution.pk
                )
                result = pool.submit(_recovery_cycle).result(timeout=10)
                assert result["internal_errors"] == 0
                assert result["published"] == 1
                assert result["lease_released"] == 5
                _assert_slot_invariants(identities, publish)
                assert publish.call_args.kwargs["args"][0] == b.documents[0].pk
                assert (
                    pending.filter(
                        recovery_published=False,
                        recovery_lease=None,
                        recovery_due_at=now + timedelta(seconds=POLICY.backoff_seconds),
                    ).count()
                    == 5
                )
                excess.refresh_from_db()
                assert excess.recovery_count == 0 and excess.recovery_task_id is None

        # The next cycle runs before the original lease would have expired.
        assert POLICY.interval_seconds < POLICY.lease_seconds
        now += timedelta(seconds=POLICY.interval_seconds)
        result = recovery.run(POLICY)
        assert result["internal_errors"] == 0
        assert result["published"] == 5
        _assert_slot_invariants(identities, publish)
        assert pending.filter(recovery_published=True, source_block="").count() == 5
        assert publish.call_count == 6
        excess.refresh_from_db()
        assert excess.recovery_count == 0 and excess.recovery_task_id is None


def _hold_institution(document):
    """Lease a staged intent, then lose the institution lock during recheck."""
    old_pending(document)
    assert recovery._stage(document.pk, document.institution_id, POLICY)
    intent = recovery._lease(document.pk, POLICY)
    assert intent is not None
    return intent


def _recovery_state(document):
    document.refresh_from_db()
    return {
        field.attname: getattr(document, field.attname)
        for field in document._meta.concrete_fields
    }


def _publish_while_locked(intent, before_release=lambda: None):
    real = recovery._release_busy

    def release(*args):
        before_release()
        return real(*args)

    def publish():
        try:
            return recovery._publish(intent, POLICY)
        finally:
            connections.close_all()

    with (
        patch.object(recovery, "_release_busy", side_effect=release) as released,
        ThreadPoolExecutor(max_workers=1) as pool,
        transaction.atomic(),
    ):
        Institution.objects.select_for_update(no_key=True).get(pk=intent.institution_id)
        result = pool.submit(publish).result(timeout=10)
    assert released.call_count == 1
    return result


@db
@pytest.mark.parametrize("dispatched", [True, False])
def test_busy_institution_returns_only_the_lease(tenants, no_broker, dispatched):
    doc = tenants[0].documents[0]
    intent = _hold_institution(doc)
    Document.objects.filter(pk=doc.pk).update(
        recovery_dispatched=dispatched, recovery_publish_failures=2
    )
    before = _recovery_state(doc)
    started = timezone.now()
    with patch.object(tasks.process_document, "apply_async") as publish:
        assert _publish_while_locked(intent) == "busy"
        assert not publish.called
    after = _recovery_state(doc)
    delay = timedelta(seconds=POLICY.backoff_seconds)
    assert started + delay <= after["recovery_due_at"] <= timezone.now() + delay
    changed = {key for key in before if before[key] != after[key]}
    assert changed == {"recovery_lease", "recovery_due_at"}
    assert after["recovery_lease"] is None


@db
def test_busy_release_ignores_a_newer_lease(tenants, no_broker):
    doc = tenants[0].documents[0]
    intent = _hold_institution(doc)
    current = {}

    def take_over():
        expire(doc)
        assert recovery._lease(doc.pk, POLICY).lease != intent.lease
        current.update(_recovery_state(doc))

    assert _publish_while_locked(intent, take_over) is None
    assert _recovery_state(doc) == current


@db
def test_busy_release_ignores_a_replaced_or_claimed_intent(tenants, no_broker):
    for doc, change in zip(
        tenants[0].documents[:2],
        ({"recovery_task_id": uuid4()}, {"recovery_published": True}),
        strict=True,
    ):
        intent = _hold_institution(doc)
        Document.objects.filter(pk=doc.pk).update(**change)
        before = _recovery_state(doc)
        assert recovery._release_busy(intent, POLICY) is None
        assert _recovery_state(doc) == before


@db
def test_busy_release_does_not_wait_for_the_document(tenants, no_broker):
    doc = tenants[0].documents[0]
    intent = _hold_institution(doc)
    before = _recovery_state(doc)

    def release():
        try:
            return recovery._release_busy(intent, POLICY)
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=1) as pool, transaction.atomic():
        Document.objects.select_for_update().get(pk=doc.pk)
        assert pool.submit(release).result(timeout=3) is None
    assert _recovery_state(doc) == before


@db
def test_deactivated_institution_is_not_published(tenants, no_broker):
    doc = tenants[0].documents[0]
    intent = _hold_institution(doc)
    institutions = Institution.objects.filter(pk=doc.institution_id)
    institutions.update(is_active=False)
    with patch.object(tasks.process_document, "apply_async") as publish:
        assert recovery._publish(intent, POLICY) == "busy"
        expire(doc)
        result = recovery.run(POLICY)
        assert (result["publication_due"], result["published"]) == (0, 0)
        assert not publish.called
        institutions.update(is_active=True)
        assert recovery.run(POLICY)["published"] == 1
    assert publish.call_args.kwargs["task_id"] == intent.task_id
    doc.refresh_from_db()
    assert doc.recovery_count == 1


@db
def test_window_generation_and_failure(tenants):
    doc = tenants[0].documents[0]
    src = old_pending(doc)
    Path(src.file.path).unlink()
    recovery.run(POLICY)
    expire(doc)
    first = doc.source_absent_since
    assert first
    recovery.run(POLICY)
    doc.refresh_from_db()
    assert doc.source_absent_since == first
    rows = Document.objects.filter(pk=doc.pk)
    rows.update(
        processing_generation=1, source_absent_since=age(), recovery_due_at=age()
    )
    recovery.run(POLICY)
    doc.refresh_from_db()
    assert doc.status == "pending" and doc.source_absent_since >= first
    rows.update(source_absent_since=age(), recovery_due_at=age())
    recovery.run(POLICY)
    doc.refresh_from_db()
    assert doc.status == "failed" and doc.processing_error == "file_missing"
    assert doc.processing_attempt == 1 and doc.source_absent_since is None


@db
def test_diagnostics(tenants, observed_events, no_broker):
    a, b = tenants
    doc = a.documents[0]
    old_pending(doc)
    with patch.object(recovery, "probe_source", side_effect=PermissionError):
        recovery.run(POLICY)
    snapshot = list(Document.objects.values())
    for tenant, count in [(a, 1), (b, 0)]:
        out = StringIO()
        call_command(
            "document_recovery_status", institution_id=tenant.institution.pk, stdout=out
        )
        assert json.loads(out.getvalue())["unavailable"] == count
    assert list(Document.objects.values()) == snapshot
    url = f"/api/documents/{doc.pk}/process/"
    assert b.api.post(url).status_code == 404
    assert a.member_api.post(url).status_code == 403
    assert a.api.post(url, {"actor_id": b.admin.pk}).status_code == 202
    assert [
        e["actor_id"]
        for e in observed_events()
        if e["event"] == "document.admin_recovery"
    ] == [a.admin.pk]


@db
def test_blocked_holding_slot_diagnostics(tenants, no_broker):
    a, b = tenants
    while len(a.documents) < 4:
        a.documents.append(
            Document.objects.create(
                institution=a.institution, assistant=a.assistants[0], name="e3"
            )
        )
    dispatched, unblocked, reserved, exhausted = a.documents
    for doc in (dispatched, unblocked, b.documents[0]):
        old_pending(doc)
    with patch.object(tasks.process_document, "apply_async"):
        assert recovery.run(POLICY)["published"] == 3

    old_pending(reserved)
    assert recovery._stage(reserved.pk, a.institution.pk, POLICY)
    for doc in (dispatched, b.documents[0]):
        expire(doc)
    blocked = {dispatched.pk, reserved.pk, b.documents[0].pk}
    real_probe = recovery.probe_source

    def probe(source, tenant):
        if source.document_id in blocked:
            raise PermissionError("synthetic storage outage")
        return real_probe(source, tenant)

    with patch.object(recovery, "probe_source", side_effect=probe):
        recovery.run(POLICY)
    Document.objects.filter(pk=exhausted.pk).update(
        recovery_kind="process",
        recovery_task_id=uuid4(),
        recovery_dispatched=True,
        source_block="storage_unavailable",
        recovery_exhausted_at=age(),
    )
    before = list(Document.objects.order_by("pk").values())
    for tenant, pending in ((a, 2), (b, 1)):
        out = StringIO()
        call_command(
            "document_recovery_status", institution_id=tenant.institution.pk, stdout=out
        )
        counts = json.loads(out.getvalue())
        holders = Document.objects.filter(
            recovery._holds_slot(), institution=tenant.institution
        ).exclude(recovery_kind="")
        assert counts["pending"] == holders.count() == pending
        assert counts["blocked_holding_slot"] == 1
    assert list(Document.objects.order_by("pk").values()) == before


@db
def test_cleanup_and_readiness(tenants, remote, no_broker):
    a, b = tenants
    assert send(a).status_code == 201
    assert send(b).status_code == 201
    with patch("apps.documents.source_storage.selected_s3", return_value=None):
        assert not readiness.compatible_storage()
    assert readiness.compatible_storage()
    for tenant in a, b:
        assert (
            tenant.api.delete(
                f"/api/documents/{tenant.documents[0].pk}/file/"
            ).status_code
            == 204
        )
    job = StorageCleanup.objects.get(institution_id=a.institution.pk)
    with patch.object(remote, "remove", side_effect=RuntimeError("synthetic")):
        assert due()["retry"] == 2
    remote._client.put_object(
        Bucket=BUCKET,
        Key=job.key,
        Body=b"x" * job.size,
        Metadata={"clarus-owner": job.token.hex, "clarus-sha256": job.digest},
    )
    result = due()
    assert result["completed"] == result["quarantined"] == 1
    assert StorageCleanup.objects.get().quarantined_at <= timezone.now()
    assert due()["quarantined"] == 0
    assert (
        remote._client.head_object(Bucket=BUCKET, Key=job.key)["ContentLength"]
        == job.size
    )


@db
def test_ambiguous_absence_does_not_retire_cleanup(tenants, remote, no_broker):
    from botocore.stub import Stubber

    a, _ = tenants
    assert send(a).status_code == 201
    assert a.api.delete(f"/api/documents/{a.documents[0].pk}/file/").status_code == 204
    with Stubber(remote._client) as stub:
        for operation in ("head_object", "get_object"):
            stub.add_client_error(operation, "404", http_status_code=404)
        assert due()["retry"] == 1
        stub.assert_no_pending_responses()
    job = StorageCleanup.objects.get()
    assert (
        not job.absence_seen and not job.quarantined_at and job.due_at > timezone.now()
    )
    assert due()["completed"] == 1


@db
def test_internal_probe_failure_is_scoped_and_backed_off(tenants, no_broker, caplog):
    a, _ = tenants
    for doc in a.documents:
        old_pending(doc)

    def probe(source, tenant):
        if source.document_id == a.documents[0].pk:
            raise RuntimeError("sensitive-probe-marker")
        return True

    with (
        patch.object(recovery, "probe_source", side_effect=probe),
        patch.object(tasks.process_document, "apply_async"),
    ):
        result = recovery.run(POLICY)
        assert result["published"] == result["internal_errors"] == 1
        assert recovery.run(POLICY)["internal_errors"] == 0
    a.documents[0].refresh_from_db()
    assert a.documents[0].source_absent_since is None
    assert "sensitive-probe-marker" not in caplog.text


@db
def test_verified_corruption_uses_worker_failure(tenants, remote, no_broker):
    a, _ = tenants
    assert send(a).status_code == 201
    src = DocumentFile.objects.get()
    remote_age(src)
    remote._client.put_object(Bucket=BUCKET, Key=src.file.name, Body=b"corrupt")
    assert recovery.run(POLICY)["invalid_source"] == 1
    src.document.refresh_from_db()
    assert src.document.status == "failed"
    assert src.document.processing_error == "corrupted_file"


def test_local_profile_requires_media(monkeypatch):
    from config.settings.production_common import production_settings

    monkeypatch.setenv("DJANGO_SECRET_KEY", "synthetic-e3")
    monkeypatch.delenv("MEDIA_ROOT", raising=False)
    with pytest.raises(ImproperlyConfigured, match="MEDIA_ROOT"):
        production_settings(local=True)


def _claimable_copies(docs, accepted):
    return [
        doc
        for doc in Document.objects.filter(pk__in=[d.pk for d in docs])
        if doc.status == Document.Status.PENDING
        and str(doc.recovery_task_id) == accepted[doc.pk]
    ]


@db
@pytest.mark.parametrize("s3", [True, False])
def test_dispatched_copies_keep_slots_while_blocked(tenants, s3, request, no_broker):
    a, b = tenants
    store = request.getfixturevalue("remote") if s3 else None
    while len(a.documents) < 10:
        a.documents.append(
            Document.objects.create(
                institution=a.institution, assistant=a.assistants[0], name="e3"
            )
        )
    sources = {}

    def prepare(index):
        doc = a.documents[index]
        if s3:
            assert send(a, index).status_code == 201
            sources[index] = DocumentFile.objects.get(document=doc)
            remote_age(sources[index])
        else:
            sources[index] = old_pending(doc)

    for index in range(5):
        prepare(index)
    with patch.object(tasks.process_document, "apply_async"):
        assert recovery.run(POLICY)["published"] == 5
    first = a.documents[:5]
    accepted = {}
    for index, doc in enumerate(first):
        doc.refresh_from_db()
        assert doc.recovery_published and doc.recovery_dispatched
        accepted[doc.pk] = str(doc.recovery_task_id)
        expire(doc)
        if index < 4:
            if s3:
                store._client.delete_object(Bucket=BUCKET, Key=sources[index].file.name)
            else:
                Path(sources[index].file.path).unlink()
    for index in range(5, 10):
        prepare(index)
    real = recovery.probe_source

    def probe(source, tenant):
        if source.document_id == first[4].pk:
            raise PermissionError("synthetic 403")
        return real(source, tenant)

    with (
        patch.object(recovery, "probe_source", side_effect=probe),
        patch.object(tasks.process_document, "apply_async") as publish,
    ):
        totals = recovery.run(POLICY)
    assert totals["published"] == publish.call_count == 0
    assert (totals["missing_source"], totals["unavailable_source"]) == (4, 1)
    assert recovery._full(a.institution.pk, POLICY)
    # Accepted copies stay valid, and no other delivery exceeds the limit.
    live = _claimable_copies(first, accepted)
    assert len(live) == POLICY.institution_limit
    for doc in live:
        assert doc.source_block and doc.recovery_count == 1
        args = (doc.pk, doc.file.pk, doc.processing_generation)
        assert processing._claim(*args, accepted[doc.pk])
    # Claims retire the copies and release their slots.
    with patch.object(tasks.process_document, "apply_async") as publish:
        assert recovery.run(POLICY)["published"] == 5
    assert {c.kwargs["args"][0] for c in publish.call_args_list} == {
        doc.pk for doc in a.documents[5:10]
    }


@db
def test_requeued_copy_blocked_before_publication_keeps_slot(tenants, no_broker):
    a, _ = tenants
    while len(a.documents) < 6:
        a.documents.append(
            Document.objects.create(
                institution=a.institution, assistant=a.assistants[0], name="e3"
            )
        )
    doc = a.documents[0]
    src = old_pending(doc)
    with patch.object(tasks.process_document, "apply_async"):
        assert recovery.run(POLICY)["published"] == 1
    doc.refresh_from_db()
    task = str(doc.recovery_task_id)
    expire(doc)
    assert recovery._stage(doc.pk, a.institution.pk, POLICY)
    doc.refresh_from_db()
    assert str(doc.recovery_task_id) == task and doc.recovery_count == 2
    assert not doc.recovery_published and doc.recovery_dispatched
    Path(src.file.path).unlink()
    for other in a.documents[1:6]:
        old_pending(other)
    with patch.object(tasks.process_document, "apply_async") as publish:
        totals = recovery.run(POLICY)
    doc.refresh_from_db()
    assert doc.source_block == "file_missing" and doc.recovery_dispatched
    assert totals["published"] == publish.call_count == POLICY.institution_limit - 1
    assert processing._claim(doc.pk, src.pk, doc.processing_generation, task)


@db
def test_undispatched_block_releases_and_readmission_respects_limit(tenants):
    a, _ = tenants
    while len(a.documents) < 6:
        a.documents.append(
            Document.objects.create(
                institution=a.institution, assistant=a.assistants[0], name="e3"
            )
        )
    doc = a.documents[0]
    src = old_pending(doc)
    assert recovery._stage(doc.pk, a.institution.pk, POLICY)
    Path(src.file.path).unlink()
    with patch.object(tasks.process_document, "apply_async") as publish:
        recovery.run(POLICY)
        doc.refresh_from_db()
        assert doc.source_block == "file_missing" and not doc.recovery_dispatched
        for other in a.documents[1:6]:
            old_pending(other)
        assert recovery.run(POLICY)["published"] == 5
        Path(src.file.path).write_bytes(b"Hello\r\n world")
        expire(doc)
        recovery.run(POLICY)
    doc.refresh_from_db()
    assert doc.source_block == "capacity" and not doc.recovery_dispatched
    assert publish.call_count == 5


@db
def test_pre_0010_writers_receive_database_defaults(tenants):
    from django.db import connection, models

    a, _ = tenants

    def legacy_insert(obj, skip):
        meta = type(obj)._meta
        fields = [
            f
            for f in meta.concrete_fields
            if f.name not in skip and not isinstance(f, models.AutoField)
        ]
        values = [f.get_db_prep_save(f.pre_save(obj, True), connection) for f in fields]
        columns = ", ".join(connection.ops.quote_name(f.column) for f in fields)
        marks = ", ".join(["%s"] * len(fields))
        with connection.cursor() as cursor:
            cursor.execute(
                f"INSERT INTO {meta.db_table} ({columns}) VALUES ({marks}) "
                f"RETURNING {connection.ops.quote_name(meta.pk.column)}",
                values,
            )
            return cursor.fetchone()[0]

    pk = legacy_insert(
        Document(institution=a.institution, assistant=a.assistants[0], name="p5"),
        {
            "source_absent_since",
            "source_block",
            "source_identity",
            "recovery_dispatched",
        },
    )
    doc = Document.objects.get(pk=pk)
    assert (doc.source_block, doc.source_identity) == ("", "")
    assert doc.recovery_dispatched is False and doc.source_absent_since is None
    key = legacy_insert(
        StorageCleanup(
            key=f"d/s3/p5/{a.institution.pk}/{pk}/" + "c" * 32,
            namespace="p5",
            token=uuid4(),
            institution_id=a.institution.pk,
            document_id=pk,
            due_at=timezone.now(),
            upload=True,
        ),
        {"digest", "size", "quarantined_at"},
    )
    job = StorageCleanup.objects.get(pk=key)
    assert job.digest == "" and job.size is None and job.quarantined_at is None
