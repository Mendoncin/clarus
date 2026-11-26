"""Real PostgreSQL/pgvector T08 integration, fake SDK only.

Use an explicitly disposable test_clarus_eval_* database. The test-only session
switch exercises the runner as an unprivileged role, then restores the owner.
"""

import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import openai
import pytest
from apps.assistants.models import Assistant
from apps.documents import indexing, processing
from apps.documents.evaluation import runner
from apps.documents.evaluation.validation import DEFAULT_DATASET, DEFAULT_MANIFEST
from apps.documents.models import Chunk, Document
from apps.institutions.models import Institution
from django.db import connection
from psycopg import sql

pytestmark = pytest.mark.django_db


@pytest.fixture
def live_options(tmp_path, settings, monkeypatch):
    name = connection.settings_dict["NAME"]
    if not name.startswith("test_clarus_eval_"):
        pytest.skip("Requires an explicitly disposable test_clarus_eval_* database")
    assert connection.vendor == "postgresql"
    role = "clarus_eval_phasec_runner"
    marker = str(uuid4())
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1 FROM pg_roles WHERE rolname=%s", [role])
        if not cursor.fetchone():
            cursor.execute(
                sql.SQL(
                    "CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE"
                ).format(sql.Identifier(role))
            )
        cursor.execute(
            sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(sql.Identifier(role))
        )
        cursor.execute(
            sql.SQL(
                "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {}"
            ).format(sql.Identifier(role))
        )
        cursor.execute(
            sql.SQL(
                "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {}"
            ).format(sql.Identifier(role))
        )
        cursor.execute(
            sql.SQL("COMMENT ON DATABASE {} IS {}").format(
                sql.Identifier(name), sql.Literal(f"clarus-ai-evaluation:{marker}")
            )
        )
        cursor.execute(
            "SELECT inet_server_addr()::text, inet_server_port(), oid FROM pg_database WHERE datname=current_database()"
        )
        address, port, oid = cursor.fetchone()
        cursor.execute(
            sql.SQL("SET SESSION AUTHORIZATION {}").format(sql.Identifier(role))
        )
    monkeypatch.setitem(connection.settings_dict, "USER", role)
    pin = {
        "database": name,
        "user": role,
        "host": connection.settings_dict["HOST"],
        "port": str(connection.settings_dict["PORT"]),
        "server_address": address,
        "server_port": port,
        "database_oid": oid,
        "marker": marker,
    }
    identity = tmp_path / "identity.json"
    identity.write_text(json.dumps(pin), encoding="utf-8")
    settings.MEDIA_ROOT = tmp_path / "private-media"
    settings.CLARUS_EVALUATION_ONLY = True
    settings.OPENAI_API_KEY = "fake-test-key"
    settings.SETTINGS_MODULE = "config.settings.evaluation"
    monkeypatch.delitem(sys.modules, "config.settings.production", raising=False)
    options = {
        "operation": "prepare-corpus",
        "manifest": str(DEFAULT_MANIFEST),
        "dataset": str(DEFAULT_DATASET),
        "identities": None,
        "previous_dataset": None,
        "split": "dev",
        "limit_cases": 2,
        "case_id": [],
        "max_tokens": 1000000,
        "max_attempts": 1,
        "report": str(tmp_path / "reports" / "prepare.json"),
        "database_identity": str(identity),
        "institution_slug": None,
        "dry_run": False,
    }
    try:
        yield options
    finally:
        with connection.cursor() as cursor:
            cursor.execute("RESET SESSION AUTHORIZATION")


@pytest.fixture
def fake_sdk(monkeypatch):
    factory = MagicMock()
    client = factory.return_value.__enter__.return_value

    def embeddings(**kwargs):
        return SimpleNamespace(
            model=kwargs["model"],
            data=[
                SimpleNamespace(index=i, embedding=[1.0] + [0.0] * 1535)
                for i in range(len(kwargs["input"]))
            ],
            usage=SimpleNamespace(
                prompt_tokens=10 * len(kwargs["input"]),
                total_tokens=10 * len(kwargs["input"]),
            ),
        )

    client.embeddings.create.side_effect = embeddings
    client.responses.create.return_value = SimpleNamespace(
        status="completed",
        output_text="Resposta sintética de integração.",
        model="fake-observed-snapshot",
        usage=SimpleNamespace(input_tokens=20, output_tokens=5, total_tokens=25),
    )
    monkeypatch.setattr(openai, "OpenAI", factory)
    return client


def prepared(options):
    report, path = runner.execute(options)
    assert report["status"] == "complete", report.get("operation_error")
    assert json.loads(path.read_text(encoding="utf-8"))["status"] == "complete"
    return report


def test_C23_real_processing_indexing_repeated_without_cost(
    live_options, fake_sdk, monkeypatch
):
    calls = []
    real_process, real_index = processing.process_document, indexing.index_document

    def process(*args):
        calls.append(("process", args[0]))
        return real_process(*args)

    def index(*args):
        calls.append(("index", args[0]))
        return real_index(*args)

    monkeypatch.setattr(processing, "process_document", process)
    monkeypatch.setattr(indexing, "index_document", index)
    report = prepared(live_options)
    assert len([c for c in calls if c[0] == "process"]) == 10
    assert len([c for c in calls if c[0] == "index"]) == 10
    assert len(report["preparation"]) == 10
    assert Document.objects.count() == 10
    assert Assistant.objects.count() == 2
    assert Institution.objects.count() == 1
    assert all(c["kind"] == "corpus_embeddings" for c in report["budget"]["calls"])
    calls.clear()
    first_count = fake_sdk.embeddings.create.call_count
    live_options["report"] = str(
        Path(live_options["report"]).with_name("prepare-again.json")
    )
    again = prepared(live_options)
    assert calls == []
    assert fake_sdk.embeddings.create.call_count == first_count
    assert again["budget"]["charged"] == 0
    assert all(d["reused_index"] for d in again["preparation"])
    assert Document.objects.count() == 10


def test_real_search_and_answer_question_scoped_budgeted(live_options, fake_sdk):
    preparation = prepared(live_options)
    live_options.update(
        operation="run", report=str(Path(live_options["report"]).with_name("run.json"))
    )
    report, path = runner.execute(live_options)
    assert report["status"] == "complete", report.get(
        "operation_error", report["cases"]
    )
    assert report["summary"]["evaluated"] == 2
    assert len(report["budget"]["calls"]) == 6
    assert report["budget"]["observed_total"] == 90
    for row in report["cases"]:
        assert row["outcome"] == "evaluated", row
        assert row["response"]["generation_model_observed"] == "fake-observed-snapshot"
        assert row["diagnostic_ranking"]
        assert row["effective_context"]
        assert not any(
            c["document_key"] == "miragem-exclusivo" for c in row["effective_context"]
        )
    assert report["index"] == preparation["index"]
    assert (
        json.loads(path.read_text(encoding="utf-8"))["budget"]["observed_total"] == 90
    )


def test_C04_extra_document_refused_without_removal_or_provider(live_options, fake_sdk):
    prep = prepared(live_options)
    institution = Institution.objects.get(slug=prep["corpus"]["institution_slug"])
    extra = Document.objects.create(
        institution=institution,
        assistant=institution.assistants.first(),
        name="outside-manifest",
    )
    before = fake_sdk.embeddings.create.call_count
    live_options["report"] = str(Path(live_options["report"]).with_name("refused.json"))
    report, _ = runner.execute(live_options)
    assert report["status"] == "aborted"
    assert report["operation_error"]["outcome"] == "isolation_violated"
    assert Document.objects.filter(pk=extra.pk).exists()
    assert fake_sdk.embeddings.create.call_count == before


@pytest.mark.parametrize(
    "change", ["model", "text", "vector", "position", "processed_text", "file"]
)
def test_C05_C24_incompatible_existing_corpus_refused(live_options, fake_sdk, change):
    prepared(live_options)
    chunk = Chunk.objects.order_by("pk").first()
    if change == "model":
        Chunk.objects.filter(pk=chunk.pk).update(embedding_model="incompatible")
    elif change == "text":
        Chunk.objects.filter(pk=chunk.pk).update(text="changed synthetic chunk")
    elif change == "vector":
        Chunk.objects.filter(pk=chunk.pk).update(embedding=[0.0, 1.0] + [0.0] * 1534)
    elif change == "position":
        Chunk.objects.filter(pk=chunk.pk).update(position=999)
    elif change == "processed_text":
        Document.objects.filter(pk=chunk.document_id).update(
            processed_text="changed synthetic text"
        )
    else:
        with chunk.document.file.file.open("wb") as stream:
            stream.write(b"synthetic bytes changed")
    before = fake_sdk.embeddings.create.call_count
    live_options["report"] = str(Path(live_options["report"]).with_name("refused.json"))
    report, _ = runner.execute(live_options)
    assert report["status"] == "aborted"
    assert report["operation_error"]["outcome"] in {
        "index_integrity",
        "corpus_incompatible",
        "isolation_violated",
    }
    assert fake_sdk.embeddings.create.call_count == before


def test_C02_server_marker_mismatch_refuses_before_write(live_options, fake_sdk):
    pin_path = Path(live_options["database_identity"])
    pin = json.loads(pin_path.read_text(encoding="utf-8"))
    pin["marker"] = str(uuid4())
    pin_path.write_text(json.dumps(pin), encoding="utf-8")
    report, _ = runner.execute(live_options)
    assert report["status"] == "aborted"
    assert report["operation_error"]["incident"]["type"] == "database_identity_mismatch"
    assert not Institution.objects.exists()
    fake_sdk.embeddings.create.assert_not_called()


def test_C07_cross_tenant_fake_search_aborts_before_generation(
    live_options, fake_sdk, monkeypatch
):
    prepared(live_options)
    extra_institution = Institution.objects.create(
        name="Instituto Horizonte de Bruma (fictício)", slug="clarus-eval-foreign"
    )
    source = Chunk.objects.first()
    source.institution_id = extra_institution.pk
    source.score = 0.99
    from apps.documents import rag

    monkeypatch.setattr(rag, "search_chunks", lambda **kw: [source])
    live_options.update(
        operation="run",
        report=str(Path(live_options["report"]).with_name("cross-tenant.json")),
    )
    report, _ = runner.execute(live_options)
    assert report["status"] == "aborted"
    assert report["cases"][0]["outcome"] == "isolation_violated"
    assert report["summary"]["retrieval_aggregates"] == {}
    fake_sdk.responses.create.assert_not_called()


def test_C16_actual_provider_not_called_with_insufficient_budget(
    live_options, fake_sdk
):
    live_options["max_tokens"] = 1
    report, _ = runner.execute(live_options)
    assert report["status"] == "incomplete"
    assert report["budget"]["denied"] == 1
    fake_sdk.embeddings.create.assert_not_called()


def test_C17_actual_retry_keeps_ambiguous_reservation(live_options, fake_sdk):
    import httpx2

    prepared(live_options)
    # Unknown usage on 429 retains each reservation; budget admits exactly one.
    error = openai.RateLimitError(
        "test",
        response=httpx2.Response(
            429, request=httpx2.Request("POST", "https://invalid.example")
        ),
        body=None,
    )
    fake_sdk.embeddings.create.side_effect = error
    live_options.update(
        operation="run",
        limit_cases=1,
        max_attempts=2,
        max_tokens=2000,
        report=str(Path(live_options["report"]).with_name("retry.json")),
    )
    before = fake_sdk.embeddings.create.call_count
    report, _ = runner.execute(live_options)
    assert report["status"] == "incomplete"
    assert len(report["budget"]["calls"]) == 1
    assert report["budget"]["calls"][0]["status"] == "infra_rate_limited"
    assert report["budget"]["denied"] == 1
    assert fake_sdk.embeddings.create.call_count == before + 1


def test_C18_embedding_auth_raw_error_aborts_without_retry(live_options, fake_sdk):
    import httpx2

    prepared(live_options)
    fake_sdk.embeddings.create.side_effect = openai.AuthenticationError(
        "sensitive fake detail",
        response=httpx2.Response(
            401, request=httpx2.Request("POST", "https://invalid.example")
        ),
        body=None,
    )
    live_options.update(
        operation="run",
        max_attempts=3,
        report=str(Path(live_options["report"]).with_name("auth.json")),
    )
    before = fake_sdk.embeddings.create.call_count
    report, path = runner.execute(live_options)
    assert report["status"] == "aborted"
    assert report["cases"][0]["outcome"] == "infra_auth"
    assert fake_sdk.embeddings.create.call_count == before + 1
    assert "sensitive fake detail" not in path.read_text(encoding="utf-8")


def test_C21_interrupt_actual_provider_preserves_reservation(live_options, fake_sdk):
    prepared(live_options)
    fake_sdk.embeddings.create.side_effect = KeyboardInterrupt()
    live_options.update(
        operation="run",
        report=str(Path(live_options["report"]).with_name("interrupt.json")),
    )
    report, path = runner.execute(live_options)
    assert report["status"] == "incomplete"
    assert report["last_processed_case_id"]
    assert report["budget"]["charged"] > 0
    assert (
        report["budget"]["calls"][0]["status"]
        == "ambiguous_failure_reservation_retained"
    )
    assert json.loads(path.read_text(encoding="utf-8"))["status"] == "incomplete"


def test_C05_other_embedding_variant_is_separate_institution(
    live_options, fake_sdk, settings
):
    first = prepared(live_options)
    settings.CLARUS_EMBEDDING_MODEL = "synthetic-other-model"
    settings.SETTINGS_MODULE = "config.settings.evaluation"
    live_options["report"] = str(Path(live_options["report"]).with_name("variant.json"))
    second = prepared(live_options)
    assert first["index"]["variant_digest"] != second["index"]["variant_digest"]
    assert first["corpus"]["institution_slug"] != second["corpus"]["institution_slug"]
    assert Institution.objects.count() == 2
    assert Document.objects.count() == 20
    assert Chunk.objects.filter(
        embedding_model=first["index"]["embedding_model"]
    ).exists()
    assert Chunk.objects.filter(embedding_model="synthetic-other-model").exists()


def test_C24_real_data_disguised_by_reserved_slug_refused(live_options, fake_sdk):
    institution = Institution.objects.create(
        slug="clarus-eval-untrusted", name="Unverified data"
    )
    Assistant.objects.create(institution=institution, name="untrusted")
    report, _ = runner.execute(live_options)
    assert report["status"] == "aborted"
    assert report["operation_error"]["outcome"] == "isolation_violated"
    fake_sdk.embeddings.create.assert_not_called()
