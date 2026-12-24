from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import timedelta
from hashlib import sha256
from io import BytesIO
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

import pytest
from apps.documents import processing, recovery, s3_storage, tasks
from apps.documents.models import Document, DocumentFile, StorageCleanup
from apps.documents.source_storage import (
    cleanup_sources,
    open_source,
    selected_s3,
)
from botocore.exceptions import EndpointConnectionError, ReadTimeoutError
from botocore.stub import Stubber
from config.settings.document_storage import document_storages
from django.core.exceptions import ImproperlyConfigured
from django.db import IntegrityError, OperationalError, connections, transaction
from django.utils import timezone
from docx import Document as Docx
from rest_framework.test import APIClient

from .test_document_files import upload, url
from .test_document_processing import pdf_bytes
from .test_documents_api import tenants as tenants  # noqa: PLC0414

BUCKET = "clarus-p5-moto-documents"
PAYLOAD = b"Clarus synthetic document.\n"
PROBE = recovery.Policy(pending_seconds=1, index_seconds=1, alert_seconds=5)


def storage_env(**overrides):
    return {
        "CLARUS_DOCUMENT_STORAGE": "s3",
        "CLARUS_S3_BUCKET": BUCKET,
        "CLARUS_S3_REGION": "us-east-1",
        "CLARUS_S3_ENDPOINT": "http://127.0.0.1:49999",
        "CLARUS_S3_CREDENTIALS": "static",
        "CLARUS_S3_ACCESS_KEY_ID": "moto-synthetic-key",
        "CLARUS_S3_SECRET_ACCESS_KEY": "moto-synthetic-secret",
        **overrides,
    }


@pytest.fixture
def remote(settings, monkeypatch, tmp_path):
    monkeypatch.setenv("MOTO_S3_CUSTOM_ENDPOINTS", "http://127.0.0.1:49999")
    moto = pytest.importorskip("moto")
    for name in (
        "AWS_PROFILE",
        "AWS_DEFAULT_PROFILE",
        "AWS_WEB_IDENTITY_TOKEN_FILE",
        "AWS_ROLE_ARN",
        "AWS_CONTAINER_CREDENTIALS_FULL_URI",
        "AWS_CONTAINER_CREDENTIALS_RELATIVE_URI",
        "AWS_SESSION_TOKEN",
        "AWS_SECURITY_TOKEN",
        "AWS_ENDPOINT_URL",
        "AWS_ENDPOINT_URL_S3",
    ):
        monkeypatch.delenv(name, raising=False)
    for name, value in {
        "AWS_CONFIG_FILE": str(tmp_path / "absent-config"),
        "AWS_SHARED_CREDENTIALS_FILE": str(tmp_path / "absent-credentials"),
        "AWS_EC2_METADATA_DISABLED": "true",
        "AWS_ACCESS_KEY_ID": "moto-synthetic-key",
        "AWS_SECRET_ACCESS_KEY": "moto-synthetic-secret",
        "AWS_DEFAULT_REGION": "us-east-1",
        "S3_IGNORE_SUBDOMAIN_BUCKETNAME": "true",
    }.items():
        monkeypatch.setenv(name, value)

    # Any missed Moto interception fails before opening a network connection.
    def forbid_network(*args, **kwargs):
        raise AssertionError("S3 tests require Moto interception")

    monkeypatch.setattr("botocore.httpsession.URLLib3Session.send", forbid_network)
    with moto.mock_aws(config={"core": {"service_whitelist": ["s3"]}}):
        settings.STORAGES = document_storages(settings.STORAGES, env=storage_env())
        storage = selected_s3()
        storage._client.create_bucket(Bucket=BUCKET)
        yield storage


@pytest.fixture
def no_broker():
    with patch.object(tasks.process_document, "delay") as send:
        yield send


def send(tenant, index=0, *, body=PAYLOAD, name="synthetic.txt", mime="text/plain"):
    return upload(tenant.api, tenant.documents[index], name, body, mime)


def due():
    StorageCleanup.objects.update(due_at=timezone.now() - timedelta(seconds=1))
    return cleanup_sources(limit=25, max_seconds=10)


def age(source):
    past = timezone.now() - timedelta(minutes=5)
    DocumentFile.objects.filter(pk=source.pk).update(created_at=past)
    Document.objects.filter(pk=source.document_id).update(updated_at=past)


@pytest.mark.parametrize(
    "name,value",
    [
        ("CLARUS_DOCUMENT_STORAGE", "unknown"),
        ("CLARUS_S3_BUCKET", ""),
        ("CLARUS_S3_BUCKET", "Public.bucket"),
        ("CLARUS_S3_REGION", ""),
        ("CLARUS_S3_ENDPOINT", ""),
        ("CLARUS_S3_ENDPOINT", "http://storage.example.org"),
        ("CLARUS_S3_ENDPOINT", "https://localhost:49999"),
        ("CLARUS_S3_ENDPOINT", "https://moto.example.org"),
        ("CLARUS_S3_ENDPOINT", "https://key:password@storage.example.org"),
        ("CLARUS_S3_ENDPOINT", "https://storage.example.org/bucket"),
        ("CLARUS_S3_ENDPOINT", "https://storage.example.org:0"),
        ("CLARUS_S3_CA_FILE", "/nonexistent/clarus-test-ca.pem"),
        ("CLARUS_S3_VERIFY_TLS", "false"),
        ("CLARUS_S3_ACL", "public-read"),
        ("CLARUS_S3_PUBLIC_URL", "true"),
        ("CLARUS_S3_ADDRESSING_STYLE", "unsupported"),
        ("CLARUS_S3_ACCESS_KEY_ID", ""),
        ("CLARUS_S3_SECRET_ACCESS_KEY", "invalid secret"),
        ("CLARUS_S3_CREDENTIALS", "identity"),
        ("CLARUS_S3_READ_TIMEOUT", "100"),
        ("CLARUS_S3_PUT_ATTEMPTS", "0"),
    ],
)
def test_production_configuration_rejects_unsafe_settings(name, value):
    env = storage_env(CLARUS_S3_ENDPOINT="https://storage.example.org")
    env[name] = value
    with pytest.raises(ImproperlyConfigured) as error:
        document_storages({}, production=True, env=env)
    assert "moto-synthetic-secret" not in str(error.value)


def test_production_settings_and_filesystem_default(settings, monkeypatch):
    from config.settings.production_common import production_settings

    for name, value in storage_env(
        CLARUS_S3_ENDPOINT="https://storage.example.org"
    ).items():
        monkeypatch.setenv(name, value)
    for name, value in {
        "DJANGO_SECRET_KEY": "synthetic-production-profile",
        "DJANGO_ALLOWED_HOSTS": "clarus.example",
        "CLARUS_PUBLIC_BASE_URL": "https://clarus.example",
        "CELERY_BROKER_URL": "rediss://synthetic:pass@broker.example/0",
        "CACHE_URL": "rediss://synthetic:pass@cache.example/0",
        "OPENAI_API_KEY": "synthetic-provider",
        "CLARUS_INSTITUTION_AI_RATE": "10/min",
    }.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("MEDIA_ROOT", raising=False)
    result = production_settings()
    assert result["STORAGES"]["default"] == settings.STORAGES["default"]
    assert result["STORAGES"]["staticfiles"] == settings.STORAGES["staticfiles"]
    assert result["STORAGES"]["document_objects"]["OPTIONS"]["verify"] is True
    monkeypatch.delenv("CLARUS_S3_BUCKET")
    with pytest.raises(ImproperlyConfigured, match="CLARUS_S3_BUCKET"):
        production_settings()
    assert document_storages(settings.STORAGES, env={}) == settings.STORAGES


@pytest.mark.django_db(transaction=True)
def test_private_streaming_download_and_cross_tenant_denial(tenants, remote, no_broker):
    a, b = tenants
    data = b"%PDF-" + b"x" * (3 * 1024 * 1024)
    with patch.object(
        remote._client, "put_object", wraps=remote._client.put_object
    ) as put:
        response = send(a, body=data, name=r"..\private-a.pdf", mime="application/pdf")
        calls = put.call_args.kwargs
        assert calls["IfNoneMatch"] == "*"
        assert "ACL" not in calls and not any(key.startswith("Grant") for key in calls)
        assert hasattr(calls["Body"], "temporary_file_path")
    assert response.status_code == 201
    assert send(b, name="private-b.txt").status_code == 201
    left, right = [DocumentFile.objects.get(document=t.documents[0]) for t in tenants]
    assert left.file.name != right.file.name
    assert "private" not in left.file.name and "private" not in right.file.name
    assert left.file.name not in str(response.json())
    assert left.storage_sha256 == sha256(data).hexdigest()
    metadata = remote._client.head_object(
        Bucket=BUCKET, Key=left.file.name, ChecksumMode="ENABLED"
    )
    assert metadata["ContentLength"] == len(data)
    assert metadata["Metadata"]["clarus-sha256"] == left.storage_sha256
    assert (
        len(remote._client.get_object_acl(Bucket=BUCKET, Key=left.file.name)["Grants"])
        == 1
    )
    with pytest.raises(NotImplementedError):
        remote.url(left.file.name)
    with pytest.raises(NotImplementedError):
        remote.path(left.file.name)
    with patch.object(
        remote._client, "get_object", wraps=remote._client.get_object
    ) as get:
        assert a.api.get(url(b.documents[0])).status_code == 404
        assert a.api.delete(url(b.documents[0])).status_code == 404
        assert upload(a.api, b.documents[0]).status_code == 404
        assert APIClient().get(url(a.documents[0])).status_code == 401
        with pytest.raises(s3_storage.StorageIntegrityError):
            open_source(right, a.institution.pk)
        assert not get.called
    with closing(a.member_api.get(url(a.documents[0]))) as download:
        assert download.status_code == 200
        assert download["Cache-Control"] == "private, no-store"
        assert download["Content-Length"] == str(len(data))
        assert b"".join(download.streaming_content) == data
    assert send(a).status_code == 409


@pytest.mark.django_db(transaction=True)
def test_envelope_and_existing_validation_publish_nothing(
    tenants, remote, no_broker, settings
):
    a, _ = tenants
    settings.CLARUS_DOCUMENT_FILE_MAX_SIZE = 256
    for name, data, mime in [
        ("empty.txt", b"", "text/plain"),
        ("large.txt", b"x" * 257, "text/plain"),
        ("invalid.exe", b"example", "text/plain"),
        ("x.pdf", b"not PDF", "application/pdf"),
        ("invalid.txt", b"truncated utf8 \xc3", "text/plain"),
        ("x.docx", b"not a zip", "text/plain"),
    ]:
        assert send(a, body=data, name=name, mime=mime).status_code == 400
    body = (
        b'--cut\r\nContent-Disposition: form-data; name="file"; filename="cut.txt"\r\n'
        b"Content-Type: text/plain\r\n\r\npart\r\n--cut\r\n"
        b'Content-Disposition: form-data; name="extra"\r\n\r\nunfinished'
    )
    response = a.api.post(
        url(a.documents[0]), body, content_type="multipart/form-data; boundary=cut"
    )
    assert response.status_code == 400
    assert not StorageCleanup.objects.exists()
    assert not DocumentFile.objects.exists()
    assert not no_broker.called


@pytest.mark.django_db(transaction=True)
def test_timeout_after_put_confirms_same_key_without_resending(
    tenants, remote, no_broker
):
    a, _ = tenants
    put = remote._client.put_object

    def accepted(**kwargs):
        put(**kwargs)
        raise ReadTimeoutError(endpoint_url="http://127.0.0.1:49999")

    with patch.object(remote._client, "put_object", side_effect=accepted) as call:
        assert send(a).status_code == 201
        assert call.call_count == 1
    assert no_broker.call_count == 1
    assert not StorageCleanup.objects.exists()


@pytest.mark.django_db(transaction=True)
def test_timeout_before_put_probes_and_retries_same_key(tenants, remote, no_broker):
    a, _ = tenants
    put = remote._client.put_object
    head = remote._client.head_object
    timeout = ReadTimeoutError(endpoint_url="http://127.0.0.1:49999")
    operations = []

    def fail_first(**kwargs):
        operations.append("put")
        if operations == ["put"]:
            raise timeout
        return put(**kwargs)

    def inspect(**kwargs):
        operations.append("head")
        return head(**kwargs)

    with (
        patch.object(remote._client, "put_object", side_effect=fail_first) as call,
        patch.object(remote._client, "head_object", side_effect=inspect),
    ):
        assert send(a).status_code == 201
        assert operations[:3] == ["put", "head", "put"]
        assert [entry.kwargs["Key"] for entry in call.call_args_list] == [
            call.call_args.kwargs["Key"]
        ] * 2


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(
    "code,http",
    [
        ("InvalidAccessKeyId", 403),
        ("AccessDenied", 403),
        ("AuthorizationHeaderMalformed", 400),
    ],
)
def test_sdk_rejection_is_sanitized_and_durable(tenants, remote, no_broker, code, http):
    a, _ = tenants
    with Stubber(remote._client) as stub:
        stub.add_client_error("put_object", code, "sensitive upstream details", http)
        response = send(a)
    assert response.status_code == 503
    assert response.json()["code"] == "storage_unavailable"
    assert "sensitive" not in str(response.json())
    assert StorageCleanup.objects.count() == 1
    assert not DocumentFile.objects.exists() and not no_broker.called


@pytest.mark.django_db(transaction=True)
def test_broken_endpoint_and_bucket_do_not_commit_attachment(
    tenants, remote, no_broker
):
    a, _ = tenants
    remote._client.delete_bucket(Bucket=BUCKET)
    assert send(a).status_code == 503
    with (
        patch.object(
            remote._client,
            "put_object",
            side_effect=EndpointConnectionError(endpoint_url="http://127.0.0.1:49999"),
        ),
        patch.object(
            remote._client,
            "head_object",
            side_effect=EndpointConnectionError(endpoint_url="http://127.0.0.1:49999"),
        ),
    ):
        assert send(a).status_code == 503
    assert StorageCleanup.objects.count() == 2
    assert not DocumentFile.objects.exists() and not no_broker.called


@pytest.mark.django_db(transaction=True)
def test_postgres_failure_leaves_owned_orphan_and_cleaner_can_resume(
    tenants, remote, no_broker
):
    a, _ = tenants
    with patch.object(
        DocumentFile, "save", side_effect=OperationalError("synthetic DB failure")
    ):
        with pytest.raises(OperationalError):
            send(a)
    orphan = StorageCleanup.objects.get()
    assert remote._client.head_object(Bucket=BUCKET, Key=orphan.key)[
        "ContentLength"
    ] == len(PAYLOAD)
    assert not DocumentFile.objects.exists() and not no_broker.called
    assert send(a).status_code == 201
    new = DocumentFile.objects.get()
    assert new.file.name != orphan.key
    assert due()["deferred"] == 1
    assert due()["completed"] == 1
    assert remote._client.head_object(Bucket=BUCKET, Key=new.file.name)[
        "ContentLength"
    ] == len(PAYLOAD)
    assert not StorageCleanup.objects.exists()


@pytest.mark.django_db(transaction=True)
def test_deletion_rolls_back_retry_does_not_remove_foreign_object(
    tenants, remote, no_broker
):
    a, b = tenants
    for tenant in tenants:
        assert send(tenant).status_code == 201
    left, right = [DocumentFile.objects.get(document=t.documents[0]) for t in tenants]
    with pytest.raises(IntegrityError), transaction.atomic():
        left.delete()
        raise IntegrityError("rollback")
    assert not StorageCleanup.objects.exists()
    assert a.api.delete(url(a.documents[0])).status_code == 204
    job = StorageCleanup.objects.get()
    with patch.object(
        remote._client,
        "delete_object",
        side_effect=s3_storage.ClientError(
            {
                "Error": {"Code": "AccessDenied"},
                "ResponseMetadata": {"HTTPStatusCode": 403},
            },
            "DeleteObject",
        ),
    ):
        assert due()["retry"] == 1
    assert StorageCleanup.objects.filter(pk=job.pk).exists()
    assert due()["completed"] == 1
    assert a.api.get(url(a.documents[0])).status_code == 404
    assert remote._client.head_object(Bucket=BUCKET, Key=right.file.name)[
        "ContentLength"
    ] == len(PAYLOAD)
    assert not StorageCleanup.objects.exists()


@pytest.mark.django_db(transaction=True)
def test_concurrent_uploads_choose_one_binding_and_preserve_winner(
    tenants, remote, no_broker
):
    a, _ = tenants
    barrier = Barrier(2)
    put = remote.put

    def simultaneous(source, upload):
        put(source, upload)
        barrier.wait(timeout=10)

    def submit(_):
        client = APIClient()
        client.credentials(**a.api._credentials)
        try:
            return upload(
                client, a.documents[0], "data.txt", PAYLOAD, "text/plain"
            ).status_code
        finally:
            connections.close_all()

    with patch.object(remote, "put", side_effect=simultaneous):
        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted(pool.map(submit, range(2))) == [201, 409]
    assert no_broker.call_count == 1
    winner = DocumentFile.objects.get()
    assert StorageCleanup.objects.get().key != winner.file.name
    assert due()["deferred"] == 1
    assert due()["completed"] == 1
    with open_source(winner, a.institution.pk) as source:
        assert source.read() == PAYLOAD


@pytest.mark.django_db(transaction=True)
def test_missing_and_denied_are_distinct_and_neither_republishes(
    tenants, remote, no_broker
):
    a, b = tenants
    assert send(a).status_code == send(b).status_code == 201
    missing, denied = [
        DocumentFile.objects.get(document=t.documents[0]) for t in tenants
    ]
    for source in missing, denied:
        age(source)
    remote._client.delete_object(Bucket=BUCKET, Key=missing.file.name)
    assert a.api.get(url(a.documents[0])).json()["code"] == "file_blob_missing"
    with (
        Stubber(remote._client) as stub,
        patch.object(tasks.process_document, "apply_async") as publish,
    ):
        stub.add_client_error("head_object", "404", http_status_code=404)
        stub.add_client_error("get_object", "NoSuchKey", http_status_code=404)
        stub.add_client_error("head_object", "AccessDenied", http_status_code=403)
        totals = recovery.run(PROBE)
        assert (totals["missing_source"], totals["unavailable_source"]) == (1, 1)
        assert totals["published"] == 0 and not publish.called
    assert recovery.run(PROBE)["eligible"] == 0


@pytest.mark.django_db(transaction=True)
def test_expired_publication_intent_rechecks_s3_before_retry(
    tenants, remote, no_broker
):
    a, _ = tenants
    assert send(a).status_code == 201
    source = DocumentFile.objects.get()
    age(source)
    assert recovery._stage(source.document_id, a.institution.pk, PROBE)
    remote._client.delete_object(Bucket=BUCKET, Key=source.file.name)
    with patch.object(tasks.process_document, "apply_async") as publish:
        assert recovery.run(PROBE)["missing_source"] == 1
        assert not publish.called
        assert recovery.run(PROBE)["publication_due"] == 0


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("extension", ["txt", "pdf", "docx"])
def test_seekable_private_source_closes_after_extract_and_checks_integrity(
    tenants, remote, no_broker, mock_index_publication, extension
):
    a, _ = tenants
    word = "Synthetic extraction"
    docx = Docx()
    docx.add_paragraph(word)
    file = BytesIO()
    docx.save(file)
    body, mime = {
        "txt": (word.encode(), "text/plain"),
        "pdf": (pdf_bytes(word), "application/pdf"),
        "docx": (
            file.getvalue(),
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ),
    }[extension]
    assert send(a, name="file." + extension, body=body, mime=mime).status_code == 201
    source = DocumentFile.objects.get()
    streams = []
    original = s3_storage.TemporaryFile

    def observe_temp(*args, **kwargs):
        stream = original(*args, **kwargs)
        streams.append(stream)
        return stream

    with patch.object(s3_storage, "TemporaryFile", side_effect=observe_temp):
        processing.process_document(source.document_id, source.pk, 0)
        assert len(streams) == 1 and streams[0].closed
        document = Document.objects.get(pk=source.document_id)
        assert document.status == Document.Status.READY
        assert word in document.processed_text
        assert mock_index_publication.called
        metadata = remote._client.head_object(Bucket=BUCKET, Key=source.file.name)[
            "Metadata"
        ]
        remote._client.put_object(
            Bucket=BUCKET,
            Key=source.file.name,
            Body=b"?" * len(body),
            Metadata=metadata,
        )
        assert processing.reset_for_processing(source.document_id) == (source.pk, 1)
        processing.process_document(source.document_id, source.pk, 0)
        assert len(streams) == 1
        processing.process_document(source.document_id, source.pk, 1)
        assert len(streams) == 2 and streams[1].closed
        document.refresh_from_db()
        assert document.processing_error == "corrupted_file"


@pytest.mark.django_db(transaction=True)
def test_collision_does_not_replace_or_delete_existing_object(
    tenants, remote, no_broker
):
    a, _ = tenants
    document = a.documents[0]
    key_uuid = uuid4()
    key = f"d/s3/{remote.namespace}/{a.institution.pk}/{document.pk}/{key_uuid.hex}"
    foreign = b"Existing synthetic content"
    remote._client.put_object(Bucket=BUCKET, Key=key, Body=foreign)
    with patch("apps.documents.source_storage.uuid4", side_effect=[key_uuid, uuid4()]):
        assert send(a).status_code == 503
    assert due()["quarantined"] == 1
    with closing(remote._client.get_object(Bucket=BUCKET, Key=key)["Body"]) as blob:
        assert blob.read() == foreign
    assert not DocumentFile.objects.exists() and not no_broker.called


@pytest.mark.django_db(transaction=True)
def test_old_files_remain_available_on_filesystem_with_s3_selected(
    tenants, settings, remote, no_broker
):
    a, _ = tenants
    both = settings.STORAGES
    settings.STORAGES = {
        name: config for name, config in both.items() if name != "document_objects"
    }
    assert send(a).status_code == 201
    local = DocumentFile.objects.get()
    assert local.storage_token is None
    settings.STORAGES = both
    with closing(a.api.get(url(a.documents[0]))) as response:
        assert b"".join(response.streaming_content) == PAYLOAD
    assert a.api.delete(url(a.documents[0])).status_code == 204
    assert not local.file.storage.exists(local.file.name)
    assert not StorageCleanup.objects.exists()


@pytest.mark.django_db(transaction=True)
def test_absent_reservation_remains_observable_for_a_later_put(
    tenants, remote, no_broker
):
    a, _ = tenants
    with Stubber(remote._client) as stub:
        stub.add_client_error("put_object", "AccessDenied", http_status_code=403)
        assert send(a).status_code == 503
    orphan = StorageCleanup.objects.get()
    assert due()["deferred"] == 1
    remote._client.put_object(
        Bucket=BUCKET,
        Key=orphan.key,
        Body=PAYLOAD,
        Metadata={"clarus-owner": orphan.token.hex, "clarus-sha256": orphan.digest},
    )
    assert due()["deferred"] == 1
    assert due()["completed"] == 1


@pytest.mark.django_db(transaction=True)
def test_cleanup_cannot_delete_a_live_reference(tenants, remote, no_broker):
    a, _ = tenants
    assert send(a).status_code == 201
    source = DocumentFile.objects.get()
    StorageCleanup.objects.create(
        key=source.file.name,
        token=source.storage_token,
        namespace=remote.namespace,
        document_id=source.document_id,
        institution_id=a.institution.pk,
        due_at=timezone.now(),
        upload=True,
    )
    with patch.object(remote._client, "delete_object") as delete:
        assert due()["quarantined"] == 1
        assert not delete.called


@pytest.mark.django_db(transaction=True)
def test_lost_postgres_commit_response_does_not_delete_committed_object(
    tenants, remote, no_broker
):
    from contextlib import contextmanager
    from types import SimpleNamespace

    from apps.documents import source_storage

    a, _ = tenants
    commits = 0

    @contextmanager
    def lose_second_ack(**kwargs):
        nonlocal commits
        with transaction.atomic(**kwargs):
            yield
        commits += 1
        if commits == 2:
            raise OperationalError("synthetic connection loss after commit")

    with (
        patch.object(
            source_storage, "transaction", SimpleNamespace(atomic=lose_second_ack)
        ),
        pytest.raises(OperationalError),
    ):
        send(a)
    source = DocumentFile.objects.get()
    assert not StorageCleanup.objects.exists()
    assert due()["completed"] == 0
    with open_source(source, a.institution.pk) as stream:
        assert stream.read() == PAYLOAD
    assert send(a).status_code == 409
    assert no_broker.call_count == 1
