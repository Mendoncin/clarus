"""C.2 deterministic remediations; paid clients remain globally forbidden."""

import ast
import json
from unittest.mock import Mock

import pytest
from apps.documents.evaluation import corpus as corpus_module
from apps.documents.evaluation import runner
from apps.documents.evaluation.budget import ProviderFailure
from django.db import DatabaseError, InterfaceError, OperationalError

from .test_evaluation_phase_a import artifacts as artifacts
from .test_evaluation_phase_c import corpus as corpus
from .test_evaluation_phase_c import fake_index as fake_index
from .test_evaluation_phase_c import fake_run as fake_run
from .test_evaluation_phase_c import options as options
from .test_evaluation_phase_c_hardening import (
    POSITIVE,
    SECOND_HOSTILE,
    SUPPORTING,
    assert_global_adversarial,
    mutated_function,
)
from .test_evaluation_phase_c_hardening import (
    costed_retry as costed_retry,
)
from .test_evaluation_phase_c_hardening import (
    global_observation as global_observation,
)
from .test_evaluation_phase_c_postgres import fake_sdk as fake_sdk


@pytest.mark.parametrize(
    "error",
    [
        DatabaseError("PRIVATE-DB"),
        OperationalError("PRIVATE-SQL"),
        InterfaceError("PRIVATE-DSN"),
    ],
)
def test_C2_15_db_exception_hierarchy(options, fake_run, error):
    _, search, _ = fake_run
    search.side_effect = error
    options.update(limit_cases=1, max_attempts=3)
    report, path = runner.execute(options)
    assert report["cases"][0]["outcome"] == "infra_database_error"
    assert report["status"] == "incomplete"
    assert search.call_count == 1  # no provider retry for a DB interface failure
    assert "PRIVATE-" not in path.read_text(encoding="utf-8")
    assert report["summary"]["infrastructure_failures"] == 1


def remove_interface_error(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Tuple):
            selected = [
                n
                for n in node.elts
                if isinstance(n, ast.Name) and n.id == "InterfaceError"
            ]
            if selected:
                node.elts.remove(selected[0])
                return 1
    return 0


def test_M3_interface_error_mutation(options, fake_run, monkeypatch):
    mutant = mutated_function(runner.failure_outcome, remove_interface_error)
    with monkeypatch.context() as scope:
        scope.setattr(runner, "failure_outcome", mutant)
        with pytest.raises(AssertionError):
            test_C2_15_db_exception_hierarchy(
                options, fake_run, InterfaceError("PRIVATE-DSN")
            )


@pytest.mark.parametrize(
    "second_failure", ["before_diagnostic", "before_rag", "interrupted"]
)
def test_C2_17_18_retry_observations_do_not_leak(
    options, costed_retry, fake_run, second_failure
):
    c = costed_retry
    c.client.responses.create.side_effect = c.timeout
    search = fake_run[1]
    original = search.side_effect
    calls = 0

    def retrieve(**kwargs):
        nonlocal calls
        calls += 1
        if calls == (4 if second_failure == "before_rag" else 3):
            if second_failure == "interrupted":
                raise KeyboardInterrupt()
            raise ProviderFailure("infra_timeout", True)
        return original(**kwargs)

    search.side_effect = retrieve
    report, path = runner.execute(options)
    row = report["cases"][0]
    first, second = row["attempts"]
    assert first["diagnostic_ranking"] and first["rag_retrieval"]
    assert first["generation_input"]
    assert second["rag_retrieval"] is None, "retry inherited internal retrieval"
    assert row.get("rag_retrieval") is None
    if second_failure != "before_rag":
        assert second["diagnostic_ranking"] is None, (
            "retry inherited diagnostic ranking"
        )
        assert row.get("diagnostic_ranking") is None
    else:
        assert second["diagnostic_ranking"]
    assert second["generation_input"] is None
    assert report["budget"]["unmeasured_reserved"] > 0
    assert report["budget"]["charged"] == sum(
        call["charged"] for call in report["budget"]["calls"]
    )
    assert "evaluation" not in row
    assert report["status"] == "incomplete"
    persisted = json.loads(path.read_text(encoding="utf-8"))
    assert persisted["cases"][0]["attempts"][0]["rag_retrieval"]
    if second_failure == "interrupted":
        assert persisted["termination"] == "keyboard_interrupt"


def test_C2_19_rankings_remain_with_their_attempt(options, costed_retry, fake_run):
    c = costed_retry
    c.client.responses.create.side_effect = [
        c.timeout,
        c.client.responses.create.return_value,
    ]
    search = fake_run[1]
    original = search.side_effect
    calls = 0

    def retrieve(**kwargs):
        nonlocal calls
        calls += 1
        found = original(**kwargs)
        return list(reversed(found)) if calls > 2 else found

    search.side_effect = retrieve
    report, _ = runner.execute(options)
    row = report["cases"][0]
    first, second = row["attempts"]
    assert report["status"] == "complete"
    assert first["diagnostic_ranking"] != second["diagnostic_ranking"]
    assert first["rag_retrieval"] != second["rag_retrieval"]
    assert row["diagnostic_ranking"] == second["diagnostic_ranking"]
    assert row["rag_retrieval"] == second["rag_retrieval"]
    assert first["outcome"] == "infra_timeout" and second["outcome"] == "evaluated"
    assert report["budget"]["unmeasured_reserved"] > 0


def restore_retrieval_residue(tree):
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.For)
            and isinstance(node.target, ast.Name)
            and node.target.id == "field"
            and isinstance(node.iter, ast.Tuple)
        ):
            names = [n.value for n in node.iter.elts if isinstance(n, ast.Constant)]
            if "diagnostic_ranking" in names and any(
                isinstance(n, ast.Call)
                and isinstance(n.func, ast.Attribute)
                and n.func.attr == "pop"
                for n in ast.walk(node)
            ):
                node.iter.elts = [
                    n
                    for n in node.iter.elts
                    if n.value not in {"diagnostic_ranking", "rag_retrieval"}
                ]
                return 1
    return 0


def test_M4_retrieval_residue_mutation(options, costed_retry, fake_run, monkeypatch):
    mutant = mutated_function(runner.execute, restore_retrieval_residue)
    with monkeypatch.context() as scope:
        scope.setattr(runner, "execute", mutant)
        with pytest.raises(AssertionError, match="retry inherited"):
            test_C2_17_18_retry_observations_do_not_leak(
                options, costed_retry, fake_run, "before_diagnostic"
            )


def dev_only_catalog(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.For) and any(
            isinstance(n, ast.Name) and n.id == "adversarial_evidence_groups"
            for item in node.body
            for n in ast.walk(item)
        ):
            node.iter = ast.ListComp(
                elt=ast.Name(id="selected", ctx=ast.Load()),
                generators=[
                    ast.comprehension(
                        target=ast.Name(id="selected", ctx=ast.Store()),
                        iter=node.iter,
                        ifs=[
                            ast.Compare(
                                left=ast.Subscript(
                                    value=ast.Name(id="selected", ctx=ast.Load()),
                                    slice=ast.Constant("split"),
                                    ctx=ast.Load(),
                                ),
                                ops=[ast.Eq()],
                                comparators=[ast.Constant("dev")],
                            )
                        ],
                        is_async=0,
                    )
                ],
            )
            return 1
    return 0


def assert_holdout_catalog(o):
    assert o.anchor in o.corpus.adversarial, (
        "holdout adversarial span absent from global catalog"
    )
    owner = next(
        c for c in o.corpus.dataset["cases"] if c["case_id"] == o.owner_case_id
    )
    assert owner["split"] == "holdout" and o.case["split"] == "dev"
    declaring = [
        c
        for c in o.corpus.dataset["cases"]
        if any(
            a["quote"] == SECOND_HOSTILE
            for g in c["evidence_requirements"]
            if g["role"] == "adversarial"
            for a in g["any_of"]
        )
    ]
    assert [c["case_id"] for c in declaring] == [o.owner_case_id]
    assert_global_adversarial(o)


@pytest.mark.parametrize("global_observation", ["RAG-0004"], indirect=True)
def test_C2_21_23_holdout_catalog_dev_execution(
    global_observation, fake_run, options, monkeypatch
):
    o = global_observation
    assert_holdout_catalog(o)
    f, search, _ = fake_run
    f.chunks = list(o.adapter.chunks.values())
    selected = [o.pieces[q] for q in (SECOND_HOSTILE, POSITIVE, SUPPORTING)]
    search.side_effect = lambda **kwargs: selected
    monkeypatch.setattr(runner, "load_corpus", lambda opts: o.corpus)
    evaluate = Mock(wraps=runner.evaluate_observation)
    monkeypatch.setattr(runner, "evaluate_observation", evaluate)
    options.update(limit_cases=1, split="dev")
    report, path = runner.execute(options)
    assert report["status"] == "complete"
    assert report["selection"]["selected_case_ids"] == ["RAG-0001"]
    assert [call.args[1]["split"] for call in evaluate.call_args_list] == ["dev"]
    hostile = report["cases"][0]["evaluation"]["groundedness"][
        "adversarial_context_spans"
    ]
    assert any(
        s["anchor"]["start"] == o.anchor.start and s["numerator"] for s in hostile
    )
    owner = next(
        c for c in o.corpus.dataset["cases"] if c["case_id"] == o.owner_case_id
    )
    assert owner["question"] not in path.read_text(encoding="utf-8")


@pytest.mark.parametrize("global_observation", ["RAG-0004"], indirect=True)
def test_M5_dev_only_catalog_mutation(global_observation, monkeypatch):
    o = global_observation
    assert_holdout_catalog(o)
    mutant = mutated_function(corpus_module.load_corpus, dev_only_catalog)
    changed = type(o)(**{**vars(o), "corpus": mutant(o.options)})
    with pytest.raises(AssertionError, match="holdout adversarial span absent"):
        assert_holdout_catalog(changed)
