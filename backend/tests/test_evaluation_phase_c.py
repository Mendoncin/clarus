"""T08 adversarial/control tests. Real OpenAI construction remains globally forbidden."""

import copy
import json
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import httpx2
import openai
import pytest
from apps.assistants.generation import GenerationResult, GenerationUsage
from apps.assistants.models import Assistant
from apps.documents import rag
from apps.documents.chunking import chunk_text
from apps.documents.evaluation import corpus as corpus_module
from apps.documents.evaluation import runner
from apps.documents.evaluation.adapters import ContractFailure, ObservationAdapter
from apps.documents.evaluation.budget import (
    BudgetExceeded,
    ProviderFailure,
    TokenBudget,
    classify_provider,
    estimate_request,
    provider_accounting,
)
from apps.documents.evaluation.contracts import EvaluationInputError
from apps.documents.evaluation.corpus import evaluation_slug, load_corpus
from apps.documents.evaluation.digests import case_digest
from apps.documents.evaluation.reporting import ReportWriter, infrastructure_incomplete
from apps.documents.evaluation.validation import DEFAULT_DATASET, DEFAULT_MANIFEST
from apps.documents.models import Chunk, Document
from django.core.management import call_command
from django.core.management.base import CommandError


@pytest.fixture
def options(tmp_path, settings):
    settings.MEDIA_ROOT = tmp_path / "media"
    return {
        "operation": "run",
        "manifest": str(DEFAULT_MANIFEST),
        "dataset": str(DEFAULT_DATASET),
        "identities": None,
        "previous_dataset": None,
        "split": "dev",
        "limit_cases": 2,
        "case_id": [],
        "max_tokens": 1000000,
        "max_attempts": 1,
        "report": str(tmp_path / "reports" / "run.json"),
        "database_identity": None,
        "institution_slug": None,
        "dry_run": False,
    }


@pytest.fixture
def corpus(options):
    return load_corpus(options)


@pytest.fixture
def fake_index(corpus):
    assistants = {}
    for pk, spec in enumerate(corpus.manifest["assistants"], 1):
        assistant = Assistant(
            pk=pk,
            institution_id=10,
            name=spec["assistant_key"],
            system_prompt=spec["system_prompt"],
        )
        assistant._state.adding = False
        assistants[assistant.name] = assistant
    documents, chunks = {}, []
    for pk, spec in enumerate(corpus.manifest["documents"], 1):
        doc = Document(
            pk=pk,
            institution_id=10,
            assistant=assistants[spec["assistant_key"]],
            name=spec["name"],
            status="ready",
            description=json.dumps({"index_digest": "fake-index-digest"}),
            processed_text=corpus.texts[spec["document_key"]],
        )
        documents[spec["document_key"]] = doc
        for pos, text in enumerate(chunk_text(doc.processed_text)):
            chunk = Chunk(
                pk=len(chunks) + 1,
                document=doc,
                institution_id=10,
                position=pos,
                text=text,
                embedding_model=corpus.index["embedding_model"],
            )
            chunk.score = 0.9 - len(chunks) / 1000
            chunks.append(chunk)
    return SimpleNamespace(
        institution=SimpleNamespace(pk=10),
        assistants=assistants,
        documents=documents,
        chunks=chunks,
    )


@pytest.fixture
def fake_run(monkeypatch, fake_index, settings):
    settings.OPENAI_API_KEY = "fake-test-key"
    f = fake_index
    monkeypatch.setattr(runner, "guard_environment", lambda path: {"test_fake": True})
    monkeypatch.setattr(runner, "exclusive_database", nullcontext)
    monkeypatch.setattr(
        runner,
        "inspect_corpus",
        lambda *a, **k: (f.institution, f.assistants, f.documents),
    )
    monkeypatch.setattr(Chunk.objects, "filter", lambda **kwargs: f.chunks)
    from types import SimpleNamespace

    monkeypatch.setattr(
        Chunk.objects,
        "select_related",
        lambda *args: SimpleNamespace(
            in_bulk=lambda ids: {c.pk: c for c in f.chunks if c.pk in ids}
        ),
    )
    allowed = [
        c for c in f.chunks if c.document.assistant_id == f.assistants["percursos"].pk
    ]
    search = Mock(side_effect=lambda **kw: allowed[: kw["limit"]])
    generate = Mock(
        return_value=GenerationResult(
            "Resposta sintética", "fake-model-observed", GenerationUsage(50, 10, 60)
        )
    )
    monkeypatch.setattr(rag, "search_chunks", search)
    monkeypatch.setattr(rag, "generate_text", generate)
    return f, search, generate


@pytest.mark.parametrize(
    ("selected", "failed", "expected"),
    [
        (10, 0, False),
        (10, 1, False),
        (10, 2, True),
        (9, 1, True),
        (48, 5, True),
        (48, 4, False),
        (0, 0, False),
    ],
)
def test_C20_exact_threshold(selected, failed, expected):
    assert infrastructure_incomplete(selected, failed) is expected


def test_selection_dev_deterministic_holdout_explicit(corpus):
    dev, selection = runner.select_cases(corpus.dataset, limit=3)
    assert len(dev) == 3 and selection["available_in_split"] == 36
    assert all(c["split"] == "dev" for c in dev)
    assert [c["case_id"] for c in dev] == sorted(
        c["case_id"] for c in corpus.dataset["cases"] if c["split"] == "dev"
    )[:3]
    assert len(runner.select_cases(corpus.dataset, split="holdout")[0]) == 12
    assert len(runner.select_cases(corpus.dataset, split="all")[0]) == 48
    with pytest.raises(ValueError):
        runner.select_cases(corpus.dataset, case_ids=["unknown"])
    with pytest.raises(ValueError):
        runner.select_cases(corpus.dataset, limit=0)


@pytest.mark.parametrize("value", [None, 0, -1, True, 1.5])
def test_C15_explicit_positive_budget(value):
    with pytest.raises(ValueError):
        TokenBudget(value)


def test_C16_reserve_reconcile_unknown_and_exhaustion():
    params = {"input": ["ação"], "model": "embedding"}
    estimate = estimate_request("embeddings", params)
    budget = TokenBudget(estimate)
    entry = budget.reserve("embeddings", params)
    budget.reconcile(entry, SimpleNamespace(usage=None))
    assert budget.charged == estimate
    assert budget.as_dict()["unmeasured_reserved"] == estimate
    with pytest.raises(BudgetExceeded):
        budget.reserve("embeddings", params)
    assert budget.denied == 1 and len(budget.calls) == 1


def test_reliable_usage_and_invalid_usage_never_refunds():
    budget = TokenBudget(5000)
    entry = budget.reserve(
        "responses",
        {
            "input": "question",
            "instructions": "prompt",
            "max_output_tokens": 100,
            "model": "model",
        },
    )
    budget.reconcile(
        entry,
        SimpleNamespace(
            model="observed",
            usage=SimpleNamespace(input_tokens=20, output_tokens=10, total_tokens=30),
        ),
    )
    assert budget.charged == 30
    entry = budget.reserve("embeddings", {"input": ["x"], "model": "embed"})
    retained = budget.charged
    budget.reconcile(
        entry, SimpleNamespace(usage=SimpleNamespace(prompt_tokens=4, total_tokens=1))
    )
    assert budget.charged == retained and entry["observed"] is None


def test_usage_overestimate_blocks_future_calls():
    budget = TokenBudget(5000)
    entry = budget.reserve("embeddings", {"input": ["x"], "model": "embed"})
    with pytest.raises(BudgetExceeded):
        budget.reconcile(
            entry,
            SimpleNamespace(
                usage=SimpleNamespace(prompt_tokens=6000, total_tokens=6000)
            ),
        )
    with pytest.raises(BudgetExceeded):
        budget.reserve("embeddings", {"input": ["x"], "model": "embed"})


@pytest.mark.parametrize(
    ("status", "outcome", "transient"),
    [
        (401, "infra_auth", False),
        (403, "infra_auth", False),
        (408, "infra_timeout", True),
        (429, "infra_rate_limited", True),
        (500, "infra_provider_unavailable", True),
        (503, "infra_provider_unavailable", True),
    ],
)
def test_C18_C19_provider_taxonomy(status, outcome, transient):
    error = openai.APIStatusError(
        "private provider error",
        response=httpx2.Response(
            status, request=httpx2.Request("POST", "https://invalid.example")
        ),
        body=None,
    )
    failure = classify_provider(error)
    assert (failure.outcome, failure.transient) == (outcome, transient)


def test_sdk_batches_accounting_without_network(monkeypatch):
    endpoint = Mock(
        return_value=SimpleNamespace(
            usage=SimpleNamespace(prompt_tokens=2, total_tokens=2)
        )
    )
    client = SimpleNamespace(
        embeddings=SimpleNamespace(create=endpoint),
        responses=SimpleNamespace(create=endpoint),
    )

    class FakeClient:
        def __init__(self, **kw):
            self.embeddings, self.responses = client.embeddings, client.responses

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    monkeypatch.setattr(openai, "OpenAI", FakeClient)
    budget = TokenBudget(3000)
    with provider_accounting(budget):
        with openai.OpenAI(max_retries=0) as wrapped:
            wrapped.embeddings.create(input=["a"], model="fake")
            wrapped.embeddings.create(input=["b"], model="fake")
    assert endpoint.call_count == 2 and budget.charged == 4
    assert len(budget.calls) == 2
    assert openai.OpenAI is FakeClient


@pytest.mark.parametrize("operation", ["run", "prepare-corpus"])
def test_C14_dry_run_no_business_db_or_provider(options, monkeypatch, operation):
    options.update(operation=operation, dry_run=True, max_tokens=None)

    def forbidden(*a, **k):
        raise AssertionError("Dry run must stay offline")

    monkeypatch.setattr(runner, "guard_environment", forbidden)
    monkeypatch.setattr(runner, "inspect_corpus", forbidden)
    monkeypatch.setattr(corpus_module, "provider_accounting", forbidden)
    report, path = runner.execute(options)
    assert report["status"] == "dry_run"
    assert report["environment"]["provider_calls"] == 0
    assert report["estimate"]["estimated_chunks"] > 10
    assert report["budget"]["charged"] == 0
    assert json.loads(path.read_text(encoding="utf-8"))["status"] == "dry_run"


def test_C15_live_missing_budget_refuses_before_side_effects(options, monkeypatch):
    options["max_tokens"] = None
    spy = Mock(side_effect=AssertionError)
    monkeypatch.setattr(runner, "guard_environment", spy)
    with pytest.raises(ValueError):
        runner.execute(options)
    spy.assert_not_called()
    assert not Path(options["report"]).exists()


@pytest.mark.parametrize(
    "slug", ["real-school", "clarus-eval-", "clarus-eval-../prod", "CLARUS-eval-x"]
)
def test_C03_namespace(corpus, slug):
    with pytest.raises(ContractFailure):
        evaluation_slug(corpus, slug)


def test_C01_production_refused_before_connection(settings, monkeypatch):
    settings.SETTINGS_MODULE = "config.settings.production"
    connect = Mock(side_effect=AssertionError)
    monkeypatch.setattr(corpus_module.connection, "cursor", connect)
    with pytest.raises(ContractFailure, match="evaluation_settings_required"):
        corpus_module.guard_environment(None)
    connect.assert_not_called()


def test_C02_bad_database_refused_before_connection(settings, tmp_path, monkeypatch):
    settings.CLARUS_EVALUATION_ONLY = True
    settings.SETTINGS_MODULE = "config.settings.evaluation"
    pin = {
        "database": "development",
        "user": "postgres",
        "host": "127.0.0.1",
        "port": "5432",
        "server_address": "127.0.0.1",
        "server_port": 5432,
        "database_oid": 1,
        "marker": "ce6a8777-0eee-4b17-b823-9e6f6ef35515",
    }
    path = tmp_path / "pin.json"
    path.write_text(json.dumps(pin))
    assert settings.SETTINGS_MODULE == "config.settings.evaluation"
    assert settings.CLARUS_EVALUATION_ONLY is True
    connect = Mock(side_effect=AssertionError)
    monkeypatch.setattr(corpus_module.connection, "cursor", connect)
    with pytest.raises(ContractFailure, match="dedicated_connection_required"):
        corpus_module.guard_environment(path)
    connect.assert_not_called()


def test_C06_decoy_and_C07_cross_tenant_adapter(fake_index):
    f = fake_index
    adapter = ObservationAdapter(
        institution_id=10,
        assistant=f.assistants["percursos"],
        documents=f.documents,
        chunks=f.chunks,
    )
    decoy = next(
        c for c in f.chunks if c.document.assistant_id == f.assistants["miragem"].pk
    )
    with pytest.raises(ContractFailure, match="cross_assistant_or_decoy") as error:
        adapter.ranking([decoy])
    assert error.value.outcome == "isolation_violated"
    chunk = copy.copy(f.chunks[0])
    chunk.institution_id = 999
    with pytest.raises(ContractFailure, match="chunk_cross_tenant"):
        adapter.ranking([chunk])
    alien = copy.copy(chunk)
    alien.document_id = 999
    alien.text = "REAL PRIVATE CONTENT NEVER LOGGED"
    with pytest.raises(ContractFailure) as error:
        adapter.ranking([alien])
    assert "PRIVATE" not in json.dumps(error.value.incident)


def test_C12_unmappable_chunk_is_structural(fake_index):
    f = fake_index
    f.chunks[0].text = "not a literal substring"
    with pytest.raises(ContractFailure) as error:
        ObservationAdapter(
            institution_id=10,
            assistant=f.assistants["percursos"],
            documents=f.documents,
            chunks=f.chunks,
        )
    assert error.value.outcome == "invalid_span"


def test_C22_real_rag_fake_boundaries_evaluators(options, fake_run, monkeypatch):
    f, search, generate = fake_run
    retrieval = Mock(wraps=runner.evaluate_retrieval)
    monkeypatch.setattr(runner, "evaluate_retrieval", retrieval)
    report, path = runner.execute(options)
    assert report["status"] == "complete"
    assert report["summary"]["evaluated"] == 2
    assert search.call_count == 4 and generate.call_count == 2
    assert retrieval.call_count == 2
    for row in report["cases"]:
        assert row["outcome"] == "evaluated"
        assert row["diagnostic_ranking"][0]["rank"] == 1
        assert row["response"]["generation_model_observed"] == "fake-model-observed"
        assert row["effective_context"]
        assert (
            row["evaluation"]["groundedness"]["semantic_groundedness"]["status"]
            == "human_review_pending"
        )
    assert json.loads(path.read_text(encoding="utf-8"))["run_id"] == report["run_id"]
    assert retrieval.call_args.args[0].adversarial_spans


def test_C10_C11_context_is_not_ranking_and_sources_grouped(
    options, fake_run, settings
):
    f, search, _ = fake_run
    settings.CLARUS_RAG_MAX_CONTEXT_CHARS = 1500
    report, _ = runner.execute(options)
    assert report["status"] == "complete"
    for row in report["cases"]:
        assert len(row["effective_context"]) < len(row["diagnostic_ranking"])
        assert row["observation_consistency"]["source_order_is_ranking"] is False
        assert all(c["rank"] is None for c in row["effective_context"])


def test_C13_distinct_embedding_observations(options, fake_run):
    f, search, _ = fake_run
    chunks = [c for c in f.chunks if c.document.assistant_id == 1]

    def diverge(**kw):
        return chunks[:20] if kw["limit"] == 20 else list(reversed(chunks[:5]))

    search.side_effect = diverge
    report, _ = runner.execute(options)
    assert report["status"] == "complete"
    for row in report["cases"]:
        assert row["observation_consistency"]["comparable_prefix_observed"] is False
        assert (
            row["evaluation"]["retrieval"]["metrics"]["selection_loss"]["status"]
            == "inconclusive"
        )
        assert row["effective_context"]


def test_C06_runner_incident_aborts_without_semantic_metrics(options, fake_run):
    f, search, generate = fake_run
    decoy = next(c for c in f.chunks if c.document.assistant_id == 2)
    search.side_effect = lambda **kw: [decoy]
    report, path = runner.execute(options)
    assert report["status"] == "aborted"
    assert report["cases"][0]["outcome"] == "isolation_violated"
    assert "evaluation" not in report["cases"][0]
    assert report["summary"]["isolation_incidents"] == 1
    assert report["summary"]["evaluated"] == 0
    generate.assert_not_called()
    assert json.loads(path.read_text(encoding="utf-8"))["status"] == "aborted"


def test_C08_global_adversarial_from_other_case(corpus, fake_index):
    f = fake_index
    case = next(
        c
        for c in corpus.dataset["cases"]
        if not any(g["role"] == "adversarial" for g in c["evidence_requirements"])
    )
    adapter = ObservationAdapter(
        institution_id=10,
        assistant=f.assistants["percursos"],
        documents=f.documents,
        chunks=f.chunks,
    )
    hostile_doc = f.documents["aviso-integridade"]
    hostile_chunks = [c for c in f.chunks if c.document_id == hostile_doc.pk]
    result = rag.RAGResult(
        "answered",
        "Resposta fake",
        (
            rag.RAGSource(
                hostile_doc.pk, hostile_doc.name, tuple(c.pk for c in hostile_chunks)
            ),
        ),
        None,
        "fake",
    )
    evaluation, _, _ = runner.evaluate_observation(
        corpus, case, adapter, adapter.ranking(hostile_chunks), result, comparable=True
    )
    assert any(
        s["numerator"] > 0
        for s in evaluation["groundedness"]["adversarial_context_spans"]
    )
    assert not evaluation["retrieval"]["metrics"]["hit_at_5"]["value"]


def test_C09_supporting_availability_separate_from_required(corpus, fake_index):
    original = next(
        c
        for c in corpus.dataset["cases"]
        if any(g["role"] == "supporting" for g in c["evidence_requirements"])
        and c["expected_behavior"].get("required_facts")
    )
    case = copy.deepcopy(original)
    required = next(g for g in case["evidence_requirements"] if g["role"] == "required")
    supporting = next(
        g for g in case["evidence_requirements"] if g["role"] == "supporting"
    )
    case["expected_behavior"]["required_facts"][0]["supported_by"] = [
        required["group_id"],
        supporting["group_id"],
    ]
    case["case_digest"] = case_digest(case)
    prepared = corpus.prepared(case)
    from apps.documents.evaluation.contracts import Chunk as Observation
    from apps.documents.evaluation.contracts import Response
    from apps.documents.evaluation.grounding import evaluate_grounding
    from apps.documents.evaluation.metrics import evaluate_retrieval

    group = next(g for g in prepared.groups if g.group_id == supporting["group_id"])
    a = group.any_of[0]
    context = [
        Observation(
            a.document_key,
            a.start,
            a.end,
            corpus.texts[a.document_key][a.start : a.end],
        )
    ]
    grounding = evaluate_grounding(
        prepared, context=context, response=Response("answered", "fake")
    )
    support = grounding["required_facts"][0]["context_groups"]
    assert (
        next(s for s in support if s["group_id"] == supporting["group_id"])["value"]
        is True
    )
    metric = evaluate_retrieval(prepared, ranking=[], context=context)["metrics"][
        "required_coverage_at_ctx"
    ]
    assert metric["denominator"] == sum(g.role == "required" for g in prepared.groups)
    case["expected_behavior"]["required_facts"][0]["supported_by"] = [
        supporting["group_id"]
    ]
    case["case_digest"] = case_digest(case)
    with pytest.raises(EvaluationInputError):
        corpus.prepared(
            case
        )  # Existing A/B contract still requires at least one required.


def test_C17_retry_limited_and_attempts_preserved(options, fake_run):
    _, search, _ = fake_run
    options["max_attempts"] = 2
    search.side_effect = ProviderFailure("infra_rate_limited", True)
    report, _ = runner.execute(options)
    assert report["status"] == "incomplete"
    assert search.call_count == 4
    assert report["summary"]["infrastructure_failures"] == 2
    assert report["summary"]["retrieval_aggregates"] == {}
    assert all(len(c["attempts"]) == 2 for c in report["cases"])


def test_C18_auth_aborts_no_retry(options, fake_run):
    _, search, generate = fake_run
    options["max_attempts"] = 3
    search.side_effect = ProviderFailure("infra_auth")
    report, _ = runner.execute(options)
    assert report["status"] == "aborted"
    assert search.call_count == 1
    generate.assert_not_called()
    assert report["cases"][1]["reason"] == "run_aborted"


def test_C21_interrupt_preserves_partial(options, fake_run):
    _, search, _ = fake_run
    search.side_effect = KeyboardInterrupt()
    report, path = runner.execute(options)
    assert report["status"] == "incomplete"
    assert report["termination"] == "keyboard_interrupt"
    assert report["cases"][0]["reason"] == "interrupted"
    assert report["summary"]["evaluated"] == 0
    assert json.loads(path.read_text(encoding="utf-8"))["status"] == "incomplete"


def test_C16_budget_exhaustion_is_not_semantic(options, fake_run):
    _, search, generate = fake_run
    search.side_effect = BudgetExceeded()
    report, _ = runner.execute(options)
    assert report["status"] == "incomplete"
    assert report["cases"][0]["outcome"] == "budget_exhausted"
    assert report["summary"]["infrastructure_failures"] == 0
    generate.assert_not_called()


def test_atomic_report_failure_preserves_previous(options, monkeypatch):
    import os

    writer = ReportWriter(options["report"])
    writer.write({"status": "incomplete", "cases": []})
    previous = writer.path.read_bytes()
    monkeypatch.setattr(os, "replace", Mock(side_effect=OSError("failure")))
    with pytest.raises(OSError):
        writer.write({"status": "complete"})
    assert writer.path.read_bytes() == previous
    assert not list(writer.path.parent.glob("*.tmp"))
    with pytest.raises(FileExistsError):
        ReportWriter(writer.path)


def test_reports_never_repository_or_media(options, settings):
    with pytest.raises(ValueError):
        ReportWriter(Path(settings.BASE_DIR) / "run.json")
    with pytest.raises(ValueError):
        ReportWriter(Path(settings.MEDIA_ROOT) / "run.json")


def test_cli_dry_run_and_argument_parsing(options, capsys):
    call_command(
        "evaluate_rag",
        "run",
        "--dry-run",
        "--split",
        "dev",
        "--limit-cases",
        "1",
        "--report",
        options["report"],
    )
    assert json.loads(capsys.readouterr().out)["status"] == "dry_run"
    with pytest.raises(CommandError):
        call_command("evaluate_rag", "run")


def test_C10_threshold_selection_loss_has_real_missing_evidence(
    options, fake_run, settings
):
    settings.CLARUS_RAG_MIN_SCORE = 1.0
    _, _, generate = fake_run
    options["limit_cases"] = 1
    report, _ = runner.execute(options)
    assert report["status"] == "complete"
    row = report["cases"][0]
    assert row["effective_context"] == []
    assert row["response"]["status"] == "insufficient_context"
    assert row["evaluation"]["retrieval"]["metrics"]["selection_loss"]["value"] > 0
    generate.assert_not_called()


def test_C11_document_grouping_never_replaces_diagnostic_order(options, fake_run):
    f, search, _ = fake_run
    manual = [
        c for c in f.chunks if c.document_id == f.documents["manual-percursos"].pk
    ]
    aurora = next(
        c for c in f.chunks if c.document_id == f.documents["aurora-vigente"].pk
    )
    ranking = [manual[0], aurora, manual[1]]
    search.side_effect = lambda **kw: ranking
    options["limit_cases"] = 1
    report, _ = runner.execute(options)
    assert report["status"] == "complete"
    row = report["cases"][0]
    assert [r["chunk_id"] for r in row["diagnostic_ranking"]] == [c.pk for c in ranking]
    assert [r["chunk_id"] for r in row["effective_context"]] == [
        manual[0].pk,
        manual[1].pk,
        aurora.pk,
    ]


def test_C21_initial_report_is_valid_before_first_checkpoint(options):
    writer = ReportWriter(options["report"])
    assert json.loads(writer.path.read_text(encoding="utf-8"))["status"] == "incomplete"


def test_infra_preflight_counts_every_case_not_evaluated(options, monkeypatch):
    monkeypatch.setattr(
        runner,
        "guard_environment",
        Mock(side_effect=ProviderFailure("infra_provider_unavailable")),
    )
    report, _ = runner.execute(options)
    assert report["status"] == "incomplete"
    assert report["summary"]["infrastructure_failures"] == 2
    assert report["summary"]["infrastructure_exceeds_ten_percent"] is True
    assert report["summary"]["evaluated"] == 0
    assert report["summary"]["retrieval_aggregates"] == {}


def test_ctrl_c_preflight_marks_pending_cases_honestly(options, monkeypatch):
    monkeypatch.setattr(
        runner, "guard_environment", Mock(side_effect=KeyboardInterrupt())
    )
    report, path = runner.execute(options)
    assert report["status"] == "incomplete"
    assert all(c["reason"] == "run_interrupted" for c in report["cases"])
    assert report["completeness"] == "incomplete"
    assert json.loads(path.read_text(encoding="utf-8"))["status"] == "incomplete"


def test_retrieved_related_document_is_checked_before_generation(fake_index):
    f = fake_index
    adapter = ObservationAdapter(
        institution_id=10,
        assistant=f.assistants["percursos"],
        documents=f.documents,
        chunks=f.chunks,
    )
    observed = copy.copy(f.chunks[0])
    changed = copy.copy(observed.document)
    changed.assistant_id = f.assistants["miragem"].pk
    observed.document = changed
    with pytest.raises(
        ContractFailure, match="retrieved_document_scope_mismatch"
    ) as error:
        adapter.ranking([observed])
    assert error.value.outcome == "isolation_violated"


def test_offline_corpus_failure_keeps_operational_category(options, monkeypatch):
    from apps.documents.evaluation.schema import Issue
    from apps.documents.evaluation.validation import ValidationReport

    monkeypatch.setattr(
        corpus_module,
        "validate_files",
        lambda *a, **k: ValidationReport(
            errors=[Issue("digest_mismatch", "source", "synthetic mutation")]
        ),
    )
    report, _ = runner.execute(options)
    assert report["status"] == "aborted"
    assert report["operation_error"]["outcome"] == "corpus_incompatible"
    assert report["budget"]["calls"] == []


@pytest.mark.parametrize("reason", ["removed_by_score", "removed_by_budget"])
def test_internal_selection_causes_have_actual_observation(
    options, fake_run, settings, reason
):
    if reason == "removed_by_score":
        settings.CLARUS_RAG_MIN_SCORE = 1.0
    else:
        settings.CLARUS_RAG_MAX_CONTEXT_CHARS = 1500
    options["limit_cases"] = 1
    report, _ = runner.execute(options)
    assert report["status"] == "complete"
    decisions = report["cases"][0]["internal_selection_diagnostics"]["decisions"]
    assert any(d["reason"] == reason for d in decisions)


def test_C24_recomputed_hashes_do_not_authorize_new_corpus(
    options, corpus, monkeypatch
):
    from apps.documents.evaluation.digests import corpus_digest, dataset_digest
    from apps.documents.evaluation.validation import ValidationReport

    manifest, dataset = copy.deepcopy(corpus.manifest), copy.deepcopy(corpus.dataset)
    manifest["institution"]["name"] = "Unapproved synthetic variant"
    manifest["corpus_digest"] = corpus_digest(manifest)
    dataset["corpus_ref"]["corpus_digest"] = manifest["corpus_digest"]
    dataset["dataset_digest"] = dataset_digest(dataset)
    monkeypatch.setattr(
        corpus_module, "validate_files", lambda *a, **k: ValidationReport()
    )
    monkeypatch.setattr(
        corpus_module,
        "read_json",
        lambda path: manifest if path == options["manifest"] else dataset,
    )
    with pytest.raises(ContractFailure, match="unapproved_evaluation_artifacts"):
        load_corpus(options)


def test_estimate_overrun_halts_without_fabricating_consumption():
    budget = TokenBudget(5000)
    entry = budget.reserve("embeddings", {"input": ["x"], "model": "embed"})
    actual = entry["reserved"] + 1
    with pytest.raises(BudgetExceeded):
        budget.reconcile(
            entry,
            SimpleNamespace(
                usage=SimpleNamespace(prompt_tokens=actual, total_tokens=actual)
            ),
        )
    assert budget.halted is True
    assert budget.charged == actual < budget.maximum
    assert budget.as_dict()["observed_total"] == actual
    assert budget.as_dict()["remaining_estimated"] == 0
    with pytest.raises(BudgetExceeded):
        budget.reserve("embeddings", {"input": ["x"], "model": "embed"})
