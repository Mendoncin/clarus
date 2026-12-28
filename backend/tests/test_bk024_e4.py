"""Focused regression coverage for operational diagnostics and known bindings."""

import json
from io import StringIO
from unittest.mock import patch

import pytest
from apps.documents.models import Document, DocumentFile
from django.core.management import call_command
from django.core.management.base import CommandError

from .test_bk024_p5_storage import BUCKET, send
from .test_bk024_p5_storage import no_broker as no_broker
from .test_bk024_p5_storage import remote as remote
from .test_documents_api import tenants as tenants

db = pytest.mark.django_db(transaction=True)


@db
def test_global_diagnostic_read_only(tenants):
    a, b = tenants
    Document.objects.filter(pk__in=[a.documents[0].pk, b.documents[0].pk]).update(
        source_block="storage_unavailable"
    )
    before = list(Document.objects.order_by("pk").values())
    output = StringIO()
    call_command("document_recovery_status", "--all", stdout=output)
    counts = json.loads(output.getvalue())
    assert counts["unavailable"] == 2
    output = StringIO()
    with pytest.raises(CommandError, match="intervention_required"):
        call_command("document_recovery_status", "--all", "--check", stdout=output)
    assert json.loads(output.getvalue()) == counts
    assert list(Document.objects.order_by("pk").values()) == before


@db
def test_periodic_cleanup_filesystem():
    out = StringIO()
    call_command("cleanup_document_objects", "--periodic", stdout=out)
    assert json.loads(out.getvalue()) == {"applicable": False}


@db
def test_directed_s3_verification(tenants, remote, no_broker):
    a, b = tenants
    assert send(a).status_code == 201
    assert send(b).status_code == 201
    source = DocumentFile.objects.get(document=b.documents[0])
    before = list(DocumentFile.objects.order_by("pk").values())
    # Enforce the runtime's known-key boundary.
    with patch.object(remote._client, "list_objects_v2", side_effect=AssertionError):
        output = StringIO()
        call_command("verify_document_objects", "--limit", "1", stdout=output)
        page = json.loads(output.getvalue())
        assert page["verified"] == 1 and not page["complete"]
        remote._client.put_object(Bucket=BUCKET, Key=source.file.name, Body=b"wrong")
        divergent = StringIO()
        with pytest.raises(CommandError, match="object_verification_failed"):
            call_command(
                "verify_document_objects",
                "--after",
                str(page["next_after"]),
                stdout=divergent,
            )
        assert json.loads(divergent.getvalue())["divergent"] == 1
        remote._client.delete_object(Bucket=BUCKET, Key=source.file.name)
        output = StringIO()
        with pytest.raises(CommandError, match="object_verification_failed"):
            call_command(
                "verify_document_objects",
                "--after",
                str(page["next_after"]),
                stdout=output,
            )
        report = json.loads(output.getvalue())
        assert report["missing"] == 1 and report["complete"]
        assert source.file.name not in output.getvalue()
    assert list(DocumentFile.objects.order_by("pk").values()) == before
