"""Transition from P5's durable intent state to E3 slot accounting."""

import json
from io import StringIO
from unittest.mock import patch
from uuid import uuid4

import pytest
from apps.documents import recovery, tasks
from apps.documents.models import Document, DocumentFile, StorageCleanup
from django.core.management import call_command
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

from .test_document_recovery import POLICY, age
from .test_documents_api import tenants as tenants
from .test_indexing import fake_embeddings as fake_embeddings

pytestmark = pytest.mark.django_db(transaction=True)
BEFORE = [("documents", "0009_private_document_objects")]
AFTER = [("documents", "0010_source_recovery")]


@pytest.fixture
def p5_schema():
    executor = MigrationExecutor(connection)
    executor.migrate(BEFORE)
    try:
        yield executor.loader.project_state(BEFORE).apps
    finally:
        MigrationExecutor(connection).migrate(AFTER)


def legacy_document(apps, tenant, name, **fields):
    model = apps.get_model("documents", "Document")
    return model.objects.create(
        institution_id=tenant.institution.pk,
        assistant_id=tenant.assistants[0].pk,
        name=name,
        **fields,
    )


def intent(**fields):
    return {
        "recovery_kind": "process",
        "recovery_task_id": uuid4(),
        "recovery_due_at": age(),
        "recovery_count": 1,
        "recovery_published": True,
        "processing_generation": 7,
        "processing_attempt": 3,
        "index_revision": 2,
        **fields,
    }


def rows(model, fields):
    return list(model.objects.order_by("pk").values(*fields))


def test_legacy_intent_initialization_and_reapplication(tenants, p5_schema):
    a, _ = tenants
    cases = {
        "published": (intent(), True),
        "reserved": (intent(recovery_published=False), True),
        "republishing": (
            intent(recovery_published=False, recovery_count=2, recovery_lease=uuid4()),
            True,
        ),
        "no_intent": ({}, False),
        "no_identity": (intent(recovery_task_id=None), False),
        "terminal": ({"status": "failed", "processing_error": "file_missing"}, False),
        "terminal_identity": (intent(status="failed"), False),
        "exhausted": (intent(recovery_count=3, recovery_exhausted_at=age()), True),
        "index": (
            intent(
                recovery_kind="index",
                status="ready",
                processed_text="Legacy text",
                processed_at=age(),
                index_status="pending",
                index_since=age(),
            ),
            False,
        ),
    }
    expected = {}
    for name, (fields, dispatched) in cases.items():
        doc = legacy_document(p5_schema, a, name, **fields)
        expected[doc.pk] = dispatched
    p5_schema.get_model("documents", "StorageCleanup").objects.create(
        key="legacy-reservation",
        namespace="p5",
        token=uuid4(),
        institution_id=a.institution.pk,
        document_id=doc.pk,
        due_at=age(),
        upload=True,
    )
    models = (Document, DocumentFile, StorageCleanup)
    legacy_models = [p5_schema.get_model("documents", m.__name__) for m in models]
    fields = [[f.attname for f in m._meta.concrete_fields] for m in legacy_models]
    before = [rows(model, names) for model, names in zip(legacy_models, fields)]

    for _ in range(2):
        MigrationExecutor(connection).migrate(AFTER)
        assert (
            dict(
                Document.objects.filter(pk__in=expected).values_list(
                    "pk", "recovery_dispatched"
                )
            )
            == expected
        )
        assert [rows(model, names) for model, names in zip(models, fields)] == before
        assert not Document.objects.exclude(
            source_block="", source_identity="", source_absent_since=None
        ).exists()
        assert StorageCleanup.objects.get().digest == ""
        MigrationExecutor(connection).migrate(BEFORE)
        assert [
            rows(model, names) for model, names in zip(legacy_models, fields)
        ] == before


@pytest.mark.parametrize("published", [True, False], ids=["published", "republishing"])
def test_legacy_deliveries_keep_slots_until_late_completion(
    tenants, p5_schema, tmp_path, fake_embeddings, published
):
    a, _ = tenants
    legacy = p5_schema.get_model("documents", "Document")
    source_model = p5_schema.get_model("documents", "DocumentFile")
    deliveries = {}
    fresh = set()
    count = 1 if published else 2
    for i in range(2 * POLICY.institution_limit):
        old = i < POLICY.institution_limit
        fields = (
            intent(recovery_published=published, recovery_count=count) if old else {}
        )
        doc = legacy_document(p5_schema, a, f"p5-{i}", **fields)
        path = tmp_path / f"p5-{i}.txt"
        payload = b"Legacy synthetic text."
        path.write_bytes(payload)
        source = source_model.objects.create(
            document_id=doc.pk,
            file=path.name,
            original_name=path.name,
            content_type="text/plain",
            size=len(payload),
        )
        source_model.objects.filter(pk=source.pk).update(created_at=age())
        legacy.objects.filter(pk=doc.pk).update(updated_at=age())
        if old:
            deliveries[doc.pk] = (
                doc.pk,
                source.pk,
                doc.processing_generation,
                str(doc.recovery_task_id),
            )
        else:
            fresh.add(doc.pk)

    MigrationExecutor(connection).migrate(AFTER)
    real_probe = recovery.probe_source

    def probe(source, tenant):
        if source.document_id in deliveries:
            raise PermissionError("synthetic storage outage")
        return real_probe(source, tenant)

    with (
        patch.object(recovery, "probe_source", side_effect=probe),
        patch.object(tasks.process_document, "apply_async") as publish,
    ):
        totals = recovery.run(POLICY, institution_id=a.institution.pk)
        assert totals["published"] == publish.call_count == 0
        assert totals["unavailable_source"] == POLICY.institution_limit
        assert recovery._full(a.institution.pk, POLICY)

    holders = Document.objects.filter(pk__in=deliveries)
    assert (
        holders.filter(
            recovery_dispatched=True,
            source_block="storage_unavailable",
            recovery_count=count,
        ).count()
        == POLICY.institution_limit
    )
    status = StringIO()
    call_command(
        "document_recovery_status", institution_id=a.institution.pk, stdout=status
    )
    assert (
        json.loads(status.getvalue())["blocked_holding_slot"]
        == POLICY.institution_limit
    )
    for args in deliveries.values():
        tasks.process_document.apply(args=args, task_id=args[-1]).get()
    assert (
        holders.filter(
            status="ready", recovery_count=count, recovery_dispatched=False
        ).count()
        == POLICY.institution_limit
    )
    with patch.object(tasks.process_document, "apply_async") as publish:
        assert (
            recovery.run(POLICY, institution_id=a.institution.pk)["published"]
            == POLICY.institution_limit
        )
        assert {c.kwargs["args"][0] for c in publish.call_args_list} == fresh
