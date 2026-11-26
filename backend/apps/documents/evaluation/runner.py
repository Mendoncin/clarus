"""BK-020 T08: sequential execution against verified synthetic DB objects."""

import json
import math
import sys
import time
from dataclasses import asdict
from unittest.mock import patch

from django.conf import settings
from django.db import DatabaseError, InterfaceError

from apps.assistants.generation import GenerationError, TransientGenerationError
from apps.documents import rag
from apps.documents.embeddings import EmbeddingError, TransientEmbeddingError
from apps.documents.models import Chunk

from .adapters import ContractFailure, ObservationAdapter, chunks_from_ranking
from .answerability import evaluate_answerability
from .budget import (
    BudgetExceeded,
    ProviderFailure,
    TokenBudget,
    estimate_request,
)
from .contracts import EvaluationInputError, Source, result
from .corpus import (
    digest,
    evaluation_slug,
    exclusive_database,
    guard_environment,
    guarded_operation,
    inspect_corpus,
    load_corpus,
    prepare_corpus,
)
from .grounding import evaluate_grounding
from .metrics import evaluate_retrieval
from .reporting import INFRA, ReportWriter, code_identity, now, summarize
from .sources import evaluate_sources


def select_cases(dataset, *, split="dev", limit=None, case_ids=()):
    if split not in {"dev", "holdout", "all"} or (
        limit is not None and (type(limit) is not int or limit <= 0)
    ):
        raise ValueError("Invalid split or --limit-cases")
    cases = sorted(
        [c for c in dataset["cases"] if split == "all" or c["split"] == split],
        key=lambda c: c["case_id"],
    )
    available = len(cases)
    requested = set(case_ids)
    if requested - {c["case_id"] for c in cases}:
        raise ValueError("--case-id is unknown or outside selected split")
    if requested:
        cases = [c for c in cases if c["case_id"] in requested]
    omitted = [c["case_id"] for c in cases[limit:]] if limit is not None else []
    cases = cases[:limit]
    if not cases:
        raise ValueError("No cases selected")
    return cases, {
        "total_dataset": len(dataset["cases"]),
        "available_in_split": available,
        "selected": len(cases),
        "split": split,
        "order": "case_id ascending",
        "selected_case_ids": [c["case_id"] for c in cases],
        "omitted_by_limit": omitted,
    }


def pipeline_identity(corpus):
    model = settings.CLARUS_GENERATION_MODEL
    return {
        "top_k": settings.CLARUS_RAG_TOP_K,
        "min_score": settings.CLARUS_RAG_MIN_SCORE,
        "max_context_chars": settings.CLARUS_RAG_MAX_CONTEXT_CHARS,
        "generation_model_configured": model,
        "reasoning_effort": "none" if model == "gpt-6-luna" else None,
        "temperature": None,
        "max_output_tokens": settings.CLARUS_GENERATION_MAX_OUTPUT_TOKENS,
        "grounding_instructions_digest": digest(rag.GROUNDING_INSTRUCTIONS),
        "grounding_reminder_digest": digest(rag.FINAL_GROUNDING_REMINDER),
        "assistant_prompt_digests": {
            a["assistant_key"]: digest(a["system_prompt"])
            for a in corpus.manifest["assistants"]
        },
        "concurrency": 1,
        "diagnostic_limit": 20,
        "embedding_batch_size": settings.CLARUS_EMBEDDING_BATCH_SIZE,
        "generation_timeout": settings.CLARUS_GENERATION_TIMEOUT,
    }


def dry_estimate(corpus, cases, operation, attempts):
    from apps.documents.chunking import chunk_text

    pieces = [piece for text in corpus.texts.values() for piece in chunk_text(text)]
    size = settings.CLARUS_EMBEDDING_BATCH_SIZE
    if type(size) is not int or size <= 0:
        raise ValueError("Invalid embedding batch size")
    corpus_estimate = 0
    corpus_calls = 0
    # Indexing batches independently per document, as production does.
    for text in corpus.texts.values():
        chunks = chunk_text(text)
        for offset in range(0, len(chunks), size):
            corpus_estimate += estimate_request(
                "embeddings", {"input": chunks[offset : offset + size]}
            )
            corpus_calls += 1
    query_estimate = sum(
        2 * estimate_request("embeddings", {"input": [c["question"].strip()]})
        for c in cases
    )
    # Upper bound of the escaped prompt using all synthetic chunks, once each.
    # Runtime reservations use the actual SDK payload; dry estimate can overstate.
    from html import escape

    all_context = "\n\n".join(escape(p, quote=False) for p in pieces)
    prompt = max(
        (a["system_prompt"] for a in corpus.manifest["assistants"]),
        key=lambda x: len(x.encode()),
    )
    generation_estimate = sum(
        estimate_request(
            "responses",
            {
                "input": all_context
                + escape(c["question"], quote=False)
                + " " * (1024 + len(pieces) * 512),
                "instructions": rag.GROUNDING_INSTRUCTIONS
                + prompt
                + rag.FINAL_GROUNDING_REMINDER
                + "\n\n\n\n",
                "max_output_tokens": settings.CLARUS_GENERATION_MAX_OUTPUT_TOKENS,
            },
        )
        for c in cases
    )
    tokens = (
        corpus_estimate
        if operation == "prepare-corpus"
        else (query_estimate + generation_estimate) * attempts
    )
    return {
        "documents": len(corpus.manifest["documents"]),
        "estimated_chunks": len(pieces),
        "estimated_provider_calls_max": corpus_calls
        if operation == "prepare-corpus"
        else len(cases) * 3 * attempts,
        "estimated_tokens_upper": tokens,
        "corpus_embeddings": corpus_estimate,
        "query_embeddings": query_estimate * attempts,
        "generation": generation_estimate * attempts,
        "assumptions": [
            "offline estimate, no database inspected",
            "preparation assumes no reusable index",
            "generation upper estimate includes all chunks and markup margin",
            "UTF-8 byte estimate is not measured provider usage",
        ],
    }


def evaluate_observation(corpus, case, adapter, diagnostic, rag_result, *, comparable):
    context, sources, response = adapter.context(rag_result)
    sources = [
        Source(
            s.document_key,
            case["scope"]["assistant_key"],
            corpus.manifest["institution"]["institution_key"],
            s.chunk_ids,
        )
        for s in sources
    ]
    prepared = corpus.prepared(case)
    retrieval = evaluate_retrieval(
        prepared, ranking=chunks_from_ranking(diagnostic), context=context
    )
    if not comparable:
        retrieval["cross_observation_selection_loss"] = retrieval["metrics"][
            "selection_loss"
        ]
        retrieval["metrics"]["selection_loss"] = result(
            status="inconclusive", reason="distinct_query_observations_diverged"
        )
    return (
        {
            "retrieval": retrieval,
            "sources": evaluate_sources(prepared, context=context, sources=sources),
            "groundedness": evaluate_grounding(
                prepared, context=context, response=response
            ),
            "answerability": evaluate_answerability(
                prepared,
                context=context,
                response=response,
                canonical_insufficiency_answer=rag.INSUFFICIENT_CONTEXT_ANSWER,
            ),
        },
        [asdict(c) for c in context],
        [asdict(s) for s in sources],
    )


def _authorize_sources(adapter, answered):
    for source in answered.sources:
        adapter.document(source.document_id, "rag_sources")
    ids = {pk for source in answered.sources for pk in source.chunk_ids}
    actual = Chunk.objects.select_related("document").in_bulk(ids)
    adapter.context(answered, actual_chunks=actual)


def execute_case(
    corpus,
    case,
    institution,
    assistants,
    documents,
    budget,
    row,
    checkpoint,
    *,
    database_identity=None,
):
    with guarded_operation(database_identity, budget, validator=guard_environment):
        return _execute_case(
            corpus, case, institution, assistants, documents, budget, row, checkpoint
        )


def _execute_case(
    corpus, case, institution, assistants, documents, budget, row, checkpoint
):
    assistant = assistants[case["scope"]["assistant_key"]]
    if (
        assistant.institution_id != institution.pk
        or assistant.name != case["scope"]["assistant_key"]
    ):
        raise ContractFailure(
            "isolation_violated", "case_assistant_scope_mismatch", "rag"
        )
    chunks = list(
        Chunk.objects.filter(document_id__in=[d.pk for d in documents.values()])
    )
    adapter = ObservationAdapter(
        institution_id=institution.pk,
        assistant=assistant,
        documents=documents,
        chunks=chunks,
    )
    budget.category = "query_embeddings"
    row["phase"] = "diagnostic_retrieval"
    diagnostic = rag.search_chunks(
        institution_id=institution.pk,
        assistant_id=assistant.pk,
        query=case["question"],
        limit=20,
    )
    row["diagnostic_ranking"] = adapter.ranking(diagnostic)
    checkpoint()
    search = rag.search_chunks
    generate = rag.generate_text
    trace = {"retrieval": None, "generation": None}

    def observed_search(**kwargs):
        row["phase"] = "rag_retrieval"
        if kwargs != {
            "institution_id": institution.pk,
            "assistant_id": assistant.pk,
            "query": case["question"],
            "limit": settings.CLARUS_RAG_TOP_K,
        }:
            raise ContractFailure(
                "isolation_violated", "rag_scope_changed", "rag_retrieval"
            )
        found = search(**kwargs)
        trace["retrieval"] = adapter.ranking(found, "rag_retrieval")
        trace["candidates"] = found
        row["rag_retrieval"] = trace["retrieval"]
        checkpoint()
        return found

    def observed_generate(**kwargs):
        row["phase"] = "generation"
        # Candidate validation occurs before this production generation boundary.
        if trace["retrieval"] is None or kwargs["assistant"].pk != assistant.pk:
            raise ContractFailure(
                "context_inconsistent", "generation_without_verified_retrieval"
            )
        selected = rag._select_context(
            trace["candidates"],
            min_score=settings.CLARUS_RAG_MIN_SCORE,
            max_context_chars=settings.CLARUS_RAG_MAX_CONTEXT_CHARS,
        )
        if kwargs["input"] != rag._build_input(case["question"], selected):
            raise ContractFailure("context_inconsistent", "generation_input_changed")
        trace["generation"] = {
            "input_digest": digest(kwargs["input"]),
            "selected_chunk_ids": [c.pk for c in selected],
        }
        row["generation_input"] = trace["generation"]
        checkpoint()
        return generate(**kwargs)

    row["phase"] = "rag_pipeline"
    with (
        patch.object(rag, "search_chunks", observed_search),
        patch.object(rag, "generate_text", observed_generate),
    ):
        answered = rag.answer_question(
            assistant=assistant,
            question=case["question"],
            max_output_tokens=settings.CLARUS_GENERATION_MAX_OUTPUT_TOKENS,
        )
    if trace["retrieval"] is None:
        raise ContractFailure(
            "context_inconsistent", "missing_rag_retrieval_observation"
        )
    selected = rag._select_context(
        trace["candidates"],
        min_score=settings.CLARUS_RAG_MIN_SCORE,
        max_context_chars=settings.CLARUS_RAG_MAX_CONTEXT_CHARS,
    )
    row["phase"] = "rag_sources"
    # Scope violations take priority over a simultaneous selection mismatch.
    _authorize_sources(adapter, answered)
    ids = [pk for s in answered.sources for pk in s.chunk_ids]
    if len(ids) != len(set(ids)) or set(ids) != {c.pk for c in selected}:
        raise ContractFailure("context_inconsistent", "source_selection_mismatch")
    if bool(selected) != (trace["generation"] is not None) or answered.status != (
        "answered" if selected else "insufficient_context"
    ):
        raise ContractFailure("context_inconsistent", "generation_status_mismatch")
    # Explain only the actual internal observation, after checking the output of
    # the unchanged production selector. Do not label the other search's causes.
    decisions = []
    selected_ids = {c.pk for c in selected}
    used = 0
    budget_stopped = False
    for candidate in trace["candidates"]:
        if budget_stopped:
            reason = "not_visited_after_context_budget"
        elif candidate.pk in selected_ids:
            reason = "selected"
            used += len(candidate.text)
        elif candidate.score < settings.CLARUS_RAG_MIN_SCORE:
            reason = "removed_by_score"
        elif used + len(candidate.text) > settings.CLARUS_RAG_MAX_CONTEXT_CHARS:
            reason = "removed_by_budget"
            budget_stopped = True
        else:
            raise ContractFailure(
                "context_inconsistent", "selection_cause_not_explained"
            )
        decisions.append({"chunk_id": candidate.pk, "reason": reason})
    row["internal_selection_diagnostics"] = {
        "basis": "actual_internal_candidates_and_verified_production_selector_output",
        "decisions": decisions,
    }
    comparable = (
        row["diagnostic_ranking"][: settings.CLARUS_RAG_TOP_K] == trace["retrieval"]
    )
    row["observation_consistency"] = {
        "distinct_query_embeddings": True,
        "comparable_prefix_observed": comparable,
        "reason": "matching_observed_prefix_distinct_calls"
        if comparable
        else "observations_diverged_cause_unknown",
        "selection_policy": "actual production _select_context checked against sources",
        "source_order_is_ranking": False,
        "causality": "selection-loss compares distinct calls; no model causality inferred",
    }
    row["phase"] = "evaluation"
    evaluation, context, sources = evaluate_observation(
        corpus,
        case,
        adapter,
        row["diagnostic_ranking"],
        answered,
        comparable=comparable,
    )
    row.update(
        evaluation=evaluation,
        effective_context=context,
        sources=sources,
        response={
            "status": answered.status,
            "answer": answered.answer,
            "generation_model_observed": answered.model,
            "usage": asdict(answered.usage) if answered.usage else None,
        },
    )


def failure_outcome(error):
    if isinstance(error, ContractFailure):
        return error.outcome, False, True
    if isinstance(error, ProviderFailure):
        return error.outcome, error.transient, error.outcome == "infra_auth"
    if isinstance(error, BudgetExceeded):
        return "budget_exhausted", False, True
    if isinstance(error, EvaluationInputError):
        return (
            error.issue.code
            if error.issue.code
            in {"invalid_span", "corpus_incompatible", "dataset_invalid"}
            else "context_inconsistent",
            False,
            True,
        )
    if isinstance(error, (TransientEmbeddingError, TransientGenerationError)):
        return "infra_provider_unavailable", True, False
    if isinstance(error, (EmbeddingError, GenerationError)):
        return "infra_provider_unavailable", False, True
    if isinstance(error, (DatabaseError, InterfaceError)):
        return "infra_database_error", False, True
    return "internal_error", False, True


def execute(options):
    operation = options["operation"]
    dry = options["dry_run"]
    maximum = options["max_tokens"]
    if maximum is not None and (type(maximum) is not int or maximum <= 0):
        raise ValueError("--max-tokens must be positive")
    if not dry and maximum is None:
        raise ValueError("--max-tokens is mandatory before any paid operation")
    attempts = options["max_attempts"]
    if type(attempts) is not int or not 1 <= attempts <= 3:
        raise ValueError("--max-attempts must be between 1 and 3")
    writer = ReportWriter(options.get("report"))
    started = time.monotonic()
    report = {
        "report_schema": "clarus.ai-evaluation.run/1",
        "run_id": writer.run_id,
        "status": "incomplete",
        "started_at": now(),
        "operation": operation,
        "modality": "dry_run" if dry else "manual_sequential",
        "code": code_identity(),
        "cases": [],
        "preparation": [],
        "limitations": [
            "No paid baseline or human approval is asserted by this runner",
            "sources identify supplied context, not per-claim attribution",
            "deterministic checks do not adjudicate semantic groundedness",
            "dataset methodological limits and pending human review remain",
            "separate query embeddings may yield different observations",
        ],
    }
    budget = TokenBudget(maximum) if maximum is not None else None

    def checkpoint():
        report["updated_at"] = now()
        report["duration_seconds"] = time.monotonic() - started
        report["summary"] = summarize(report["cases"])
        report["completeness"] = (
            "incomplete"
            if report["summary"]["not_evaluated"]
            or report["status"] in {"incomplete", "aborted"}
            else "complete"
        )
        if "operation_error" in report:
            report["summary"]["operation_error"] = report["operation_error"]["outcome"]
        report["budget"] = (
            budget.as_dict() if budget else {"maximum": None, "calls": [], "charged": 0}
        )
        writer.write(report)

    checkpoint()
    phase = "offline_validation"
    try:
        corpus = load_corpus(options)
        cases, selection = select_cases(
            corpus.dataset,
            split=options["split"],
            limit=options["limit_cases"],
            case_ids=options["case_id"],
        )
        slug = evaluation_slug(corpus, options.get("institution_slug"))
        report.update(
            dataset={
                k: corpus.dataset[k]
                for k in ("dataset_id", "dataset_version", "dataset_digest")
            },
            corpus={
                "manifest_path": str(options["manifest"]),
                "manifest_digest": digest(corpus.manifest),
                "institution_slug": slug,
                **{
                    k: corpus.manifest[k]
                    for k in ("corpus_id", "corpus_version", "corpus_digest")
                },
                "documents": corpus.manifest["documents"],
            },
            index=dict(corpus.index),
            pipeline=pipeline_identity(corpus),
            selection=selection,
            global_adversarial_catalog=[asdict(a) for a in corpus.adversarial],
            validation=corpus.validation,
        )
        if operation == "run":
            report["cases"] = [
                {
                    "case_id": c["case_id"],
                    "case_digest": c["case_digest"],
                    "outcome": "skipped",
                    "reason": "preflight_pending",
                    "attempts": [],
                }
                for c in cases
            ]
        estimate = dry_estimate(corpus, cases, operation, attempts)
        estimate["budget_feasible_estimate"] = (
            None if maximum is None else estimate["estimated_tokens_upper"] <= maximum
        )
        report["estimate"] = estimate
        if (
            type(settings.CLARUS_EMBEDDING_DIMENSIONS) is not int
            or settings.CLARUS_EMBEDDING_DIMENSIONS != 1536
            or not isinstance(settings.CLARUS_EMBEDDING_MODEL, str)
            or not settings.CLARUS_EMBEDDING_MODEL.strip()
            or type(settings.CLARUS_RAG_TOP_K) is not int
            or not 1 <= settings.CLARUS_RAG_TOP_K <= 50
            or type(settings.CLARUS_RAG_MIN_SCORE) not in (int, float)
            or not -1 <= settings.CLARUS_RAG_MIN_SCORE <= 1
            or type(settings.CLARUS_RAG_MAX_CONTEXT_CHARS) is not int
            or settings.CLARUS_RAG_MAX_CONTEXT_CHARS < 1500
            or not isinstance(settings.CLARUS_GENERATION_MODEL, str)
            or not settings.CLARUS_GENERATION_MODEL.strip()
            or type(settings.CLARUS_GENERATION_TIMEOUT) not in (int, float)
            or not math.isfinite(settings.CLARUS_GENERATION_TIMEOUT)
            or settings.CLARUS_GENERATION_TIMEOUT <= 0
            or type(settings.CLARUS_GENERATION_MAX_OUTPUT_TOKENS) is not int
            or settings.CLARUS_GENERATION_MAX_OUTPUT_TOKENS <= 0
        ):
            raise ContractFailure(
                "corpus_incompatible", "invalid_pipeline_configuration", "preflight"
            )
        if dry:
            if (
                getattr(settings, "SETTINGS_MODULE", "") == "config.settings.production"
                or "config.settings.production" in sys.modules
            ):
                raise ContractFailure(
                    "corpus_incompatible",
                    "production_settings_forbidden",
                    "environment",
                )
            for row in report["cases"]:
                row["reason"] = "dry_run_no_evaluation"
            report["status"] = "dry_run"
            report["environment"] = {
                "database_checked": False,
                "business_writes": False,
                "provider_calls": 0,
            }
            return report, writer.path
        phase = "environment_preflight"
        report["environment"] = guard_environment(options.get("database_identity"))
        if (
            not isinstance(settings.OPENAI_API_KEY, str)
            or not settings.OPENAI_API_KEY.strip()
        ):
            raise ProviderFailure("infra_auth")
        with exclusive_database(corpus):
            # Complete preflight before *any* business write or provider call.
            institution, assistants, documents = inspect_corpus(
                corpus, slug, require_ready=operation == "run"
            )
            if institution is not None:
                report["corpus"]["institution_id_transient"] = institution.pk
                report["index"]["document_index_digests_observed"] = {
                    key: json.loads(doc.description)["index_digest"]
                    for key, doc in documents.items()
                    if "index_digest" in json.loads(doc.description)
                }
            if operation == "prepare-corpus":
                phase = "corpus_preparation"

                def prepared(row):
                    report["preparation"].append(row)
                    checkpoint()

                prepare_corpus(
                    corpus,
                    slug,
                    budget,
                    prepared,
                    database_identity=options.get("database_identity"),
                )
                institution, _, documents = inspect_corpus(
                    corpus, slug, require_ready=True
                )
                report["corpus"]["institution_id_transient"] = institution.pk
                report["index"]["document_index_digests_observed"] = {
                    key: json.loads(doc.description)["index_digest"]
                    for key, doc in documents.items()
                }
                report["status"] = "complete"
            else:
                phase = "case_execution"
                report["cases"] = [
                    {
                        "case_id": c["case_id"],
                        "case_digest": c["case_digest"],
                        "outcome": "skipped",
                        "reason": "not_yet_attempted",
                        "attempts": [],
                    }
                    for c in cases
                ]
                checkpoint()
                abort = False
                for case, row in zip(cases, report["cases"], strict=True):
                    report["last_processed_case_id"] = case["case_id"]
                    case_started = time.monotonic()
                    for attempt in range(1, attempts + 1):
                        call_start = len(budget.calls)
                        row.pop("generation_input", None)
                        for field in (
                            "diagnostic_ranking",
                            "rag_retrieval",
                            "internal_selection_diagnostics",
                            "observation_consistency",
                            "effective_context",
                            "sources",
                            "response",
                            "evaluation",
                            "incidents",
                        ):
                            row.pop(field, None)
                        row["phase"] = "case_preflight"
                        row["attempts"].append({"number": attempt, "started_at": now()})
                        try:
                            # Detect index changes between cases and observations.
                            inspect_corpus(corpus, slug, require_ready=True)
                            execute_case(
                                corpus,
                                case,
                                institution,
                                assistants,
                                documents,
                                budget,
                                row,
                                checkpoint,
                                database_identity=options.get("database_identity"),
                            )
                            row["phase"] = "index_verification"
                            inspect_corpus(corpus, slug, require_ready=True)
                            row.update(outcome="evaluated", reason=None)
                            row["attempts"][-1]["outcome"] = "evaluated"
                            break
                        except KeyboardInterrupt:
                            row.update(outcome="skipped", reason="interrupted")
                            row["attempts"][-1]["outcome"] = "skipped"
                            raise
                        except Exception as error:
                            outcome, transient, fatal = failure_outcome(error)
                            row.update(outcome=outcome, reason=outcome)
                            row["attempts"][-1]["outcome"] = outcome
                            # Never expose exception messages, SQL, credentials or foreign content.
                            row["attempts"][-1]["error_type"] = type(error).__name__
                            row.pop("evaluation", None)
                            if isinstance(error, ContractFailure):
                                row["incidents"] = [
                                    {"case_id": case["case_id"], **error.incident}
                                ]
                            if fatal:
                                abort = True
                            if not transient or attempt == attempts:
                                break
                        finally:
                            row["attempts"][-1]["generation_input"] = row.get(
                                "generation_input"
                            )
                            for field in (
                                "diagnostic_ranking",
                                "rag_retrieval",
                                "internal_selection_diagnostics",
                                "observation_consistency",
                                "effective_context",
                                "sources",
                                "response",
                                "evaluation",
                                "incidents",
                            ):
                                row["attempts"][-1][field] = row.get(field)
                            row["attempts"][-1]["phase"] = row["phase"]
                            row["attempts"][-1]["failed"] = (
                                row["attempts"][-1]["outcome"] != "evaluated"
                            )
                            row["attempts"][-1]["finished_at"] = now()
                            row["attempts"][-1]["provider_calls"] = budget.calls[
                                call_start:
                            ]
                            row["latency_seconds"] = time.monotonic() - case_started
                            checkpoint()
                    report["last_processed_case_id"] = case["case_id"]
                    if abort:
                        for pending in report["cases"]:
                            if pending["reason"] == "not_yet_attempted":
                                pending["reason"] = "run_aborted"
                                pending["blocked_by"] = row["outcome"]
                        report["status"] = (
                            "incomplete"
                            if row["outcome"] == "budget_exhausted"
                            or row["outcome"] in INFRA - {"infra_auth"}
                            else "aborted"
                        )
                        break
                else:
                    report["status"] = (
                        "complete"
                        if all(c["outcome"] == "evaluated" for c in report["cases"])
                        else "incomplete"
                    )
                summary = summarize(report["cases"])
                if (
                    summary["infrastructure_exceeds_ten_percent"]
                    and report["status"] != "aborted"
                ):
                    report["status"] = "incomplete"
        return report, writer.path
    except KeyboardInterrupt:
        report.update(status="incomplete", termination="keyboard_interrupt")
        for row in report["cases"]:
            if row["outcome"] == "skipped" and row["reason"] in {
                "preflight_pending",
                "not_yet_attempted",
            }:
                row["reason"] = "run_interrupted"
        return report, writer.path
    except Exception as error:
        outcome, _, _ = failure_outcome(error)
        report.update(
            status="incomplete"
            if outcome == "budget_exhausted" or outcome in INFRA - {"infra_auth"}
            else "aborted",
            operation_error={
                "outcome": outcome,
                "error_type": type(error).__name__,
                "phase": phase,
                "failed": True,
            },
        )
        for row in report["cases"]:
            if row["outcome"] == "skipped" and row["reason"] in {
                "preflight_pending",
                "not_yet_attempted",
            }:
                row.update(
                    outcome=outcome if outcome in INFRA else "skipped",
                    reason="preflight_failed",
                )
        if isinstance(error, ContractFailure):
            report["operation_error"]["incident"] = error.incident
        return report, writer.path
    finally:
        report["finished_at"] = now()
        checkpoint()
