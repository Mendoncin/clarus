"""Restore one PostgreSQL dump and the associated private document generation."""

import hashlib
import io
import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import boto3
import django
import documents
import restore
from django.conf import settings
from django.core.management import call_command
from django.db import connection, connections
from moto import mock_aws

BUCKET = "clarus-lab-documents"
RECOVERY = "clarus-lab-recovery"
ENDPOINT = "http://127.0.0.1:49999"
PAYLOADS = [b"first disposable document\n", b"second disposable document\n"]
SYSTEM = "staging"

os.environ["CLARUS_DOCUMENT_STORAGE"] = "s3"
os.environ["CLARUS_S3_BUCKET"] = BUCKET
os.environ["CLARUS_S3_REGION"] = "us-east-1"
os.environ["CLARUS_S3_ENDPOINT"] = ENDPOINT
os.environ["CLARUS_S3_CREDENTIALS"] = "static"
os.environ["CLARUS_S3_ACCESS_KEY_ID"] = "synthetic-laboratory"
os.environ["CLARUS_S3_SECRET_ACCESS_KEY"] = "synthetic-laboratory"

django.setup()

from apps.assistants.models import Assistant  # noqa: E402
from apps.documents.models import Document, DocumentFile  # noqa: E402
from apps.documents.source_storage import selected_s3  # noqa: E402
from apps.institutions.models import Institution  # noqa: E402
from config import readiness  # noqa: E402
from config.settings.document_storage import document_storages  # noqa: E402
from django.core.files.base import ContentFile  # noqa: E402
from django.core.management.base import CommandError  # noqa: E402
from django.db.migrations.recorder import MigrationRecorder  # noqa: E402


def no_network(*args, **kwargs):
    raise AssertionError("The SDK may use only Moto interception")


def seed():
    institution = Institution.objects.create(name="Disposable", slug="disposable")
    assistant = Assistant.objects.create(name="Disposable", institution=institution)
    storage = selected_s3()
    for content in PAYLOADS:
        document = Document.objects.create(
            name="Synthetic", institution=institution, assistant=assistant
        )
        token = uuid4()
        key = f"{documents.PREFIX}{storage.namespace}/{institution.pk}/{document.pk}/{token.hex}"
        source = DocumentFile.objects.create(
            document=document,
            file=key,
            original_name="synthetic.txt",
            content_type="text/plain",
            size=len(content),
            storage_token=token,
            storage_sha256=documents.digest(content),
        )
        storage.put(source, ContentFile(content))


def database_evidence(dump_sha256):
    assert readiness.migrations() and readiness.compatible_storage()
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT environment, point, logical_database, release FROM local_recovery_point"
        )
        environment, point, database, release = cursor.fetchone()
    return {
        "environment": environment,
        "point": point,
        "database": database,
        "release": release,
        "dump_sha256": dump_sha256,
        "migrations": sorted(
            ".".join(row) for row in MigrationRecorder(connection).applied_migrations()
        ),
        "bindings": [
            dict(
                key=source.file.name,
                sha256=source.storage_sha256,
                size=source.size,
                metadata={
                    "clarus-owner": source.storage_token.hex,
                    "clarus-sha256": source.storage_sha256,
                },
                document=source.document_id,
                institution=source.document.institution_id,
            )
            for source in DocumentFile.objects.select_related("document").order_by("id")
        ],
    }


def verify_page(cursor):
    output = io.StringIO()
    call_command("verify_document_objects", after=cursor, limit=1, stdout=output)
    return json.loads(output.getvalue())


class WriteOnly:
    def __init__(self, client):
        self.client = client

    def get_paginator(self, name):
        assert name == "list_objects_v2"
        paginator = self.client.get_paginator(name)

        class SourceOnly:
            @staticmethod
            def paginate(**request):
                assert request["Bucket"] == BUCKET
                return paginator.paginate(**request)

        return SourceOnly()

    def get_object(self, **request):
        assert request["Bucket"] == BUCKET
        return self.client.get_object(**request)

    def put_object(self, **request):
        assert request["Bucket"] == RECOVERY
        return self.client.put_object(**request)


def main(container, work):
    mock_config = {"core": {"service_whitelist": ["s3"]}}
    settings.STORAGES = document_storages(settings.STORAGES, env=os.environ)
    call_command("migrate", interactive=False, verbosity=0)
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    with patch("botocore.httpsession.URLLib3Session.send", no_network):
        with mock_aws(config=mock_config):
            client = selected_s3()._client
            for bucket in (BUCKET, RECOVERY):
                client.create_bucket(Bucket=bucket)
            seed()
            with connection.cursor() as cursor:
                cursor.execute(
                    "CREATE TABLE local_recovery_point (environment text, point text, logical_database text, release text)"
                )
                cursor.execute(
                    "INSERT INTO local_recovery_point VALUES (%s,%s,%s,%s)",
                    [SYSTEM, uuid4().hex, "clarus_local", revision],
                )
            # Synthetic writers have stopped here. Bind the logical point,
            # actual PostgreSQL dump, persisted links and generation together.
            with (work / "db.dump").open("wb") as stream:
                subprocess.run(
                    [
                        "docker",
                        "exec",
                        container,
                        "pg_dump",
                        "-U",
                        "postgres",
                        "-Fc",
                        "clarus_source",
                    ],
                    check=True,
                    stdout=stream,
                )
            dump_hash = hashlib.sha256((work / "db.dump").read_bytes()).hexdigest()
            point = database_evidence(dump_hash)
            copied = documents.copy(
                WriteOnly(client), SYSTEM, BUCKET, RECOVERY, work / "backup"
            )
            point.update(
                source=BUCKET,
                generation=copied["generation"],
                inventory_sha256=copied["inventory_sha256"],
            )
            # Transport only the recovery artifacts into a fresh isolated S3
            # simulation, keeping the application's original logical namespace.
            transfer = []
            for key in client.list_objects_v2(Bucket=RECOVERY)["Contents"]:
                data, result = documents.read(
                    client, RECOVERY, key["Key"], restore.MAX_INVENTORY
                )
                transfer.append(
                    (key["Key"], data, result["Metadata"], result["ContentType"])
                )

        with (work / "db.dump").open("rb") as stream:
            assert (
                hashlib.file_digest(stream, "sha256").hexdigest()
                == point["dump_sha256"]
            )
            stream.seek(0)
            subprocess.run(
                [
                    "docker",
                    "exec",
                    "-i",
                    container,
                    "pg_restore",
                    "-U",
                    "postgres",
                    "--exit-on-error",
                    "-d",
                    "clarus_restored",
                ],
                stdin=stream,
                check=True,
            )
        connection.close()
        connections.databases["default"]["NAME"] = "clarus_restored"
        assert settings.DATABASES["default"]["NAME"] == "clarus_restored"
        with mock_aws(config=mock_config):
            reader = boto3.client("s3", region_name="us-east-1", endpoint_url=ENDPOINT)
            for bucket in (RECOVERY, BUCKET):
                reader.create_bucket(Bucket=bucket)
            for key, data, metadata, content_type in transfer:
                documents.checked_put(
                    reader,
                    RECOVERY,
                    key,
                    data,
                    Metadata=metadata,
                    ContentType=content_type,
                )
            info = restore.generation(reader, SYSTEM, RECOVERY, point["generation"])
            restore.restore_objects(
                reader, reader, RECOVERY, BUCKET, info, isolated_source_name=True
            )
            recovered = database_evidence(dump_hash)
            result = restore.qualify(point, recovered, info, verify_page)
            assert result["documents_verified"] == len(PAYLOADS) and result[
                "objects_verified"
            ] == len(PAYLOADS)

            for changed in (
                dict(recovered, environment="production"),
                dict(recovered, point="different"),
                dict(recovered, release="different"),
                dict(recovered, bindings=recovered["bindings"][:-1]),
            ):
                try:
                    restore.qualify(point, changed, info, verify_page)
                except ValueError:
                    continue
                raise AssertionError("incompatible restored state accepted")
            reader.delete_object(Bucket=BUCKET, Key=recovered["bindings"][0]["key"])
            try:
                restore.qualify(point, recovered, info, verify_page)
            except CommandError:
                pass
            else:
                raise AssertionError(
                    "missing restored object passed verify_document_objects"
                )
            print(
                json.dumps(
                    {
                        **result,
                        "environment": SYSTEM,
                        "database_point": point["point"],
                        "dump_sha256": dump_hash,
                        "generation": copied["generation"],
                        "inventory_sha256": copied["inventory_sha256"],
                        "release": revision,
                        "migrations": len(point["migrations"]),
                        "negative_cases": 5,
                    },
                    sort_keys=True,
                )
            )


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]))
