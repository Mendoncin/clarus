"""Independent ff07f4b goldens, fresh-child preparation and adversarial controls."""

import copy
import importlib
import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest
from apps.documents.evaluation import scoring_client as client
from apps.documents.evaluation.digests import canonical_bytes

from .ef02_support import (
    GOLDEN_IDS,
    ROOT,
    archive_reference,
    artifact_spec,
    first_difference,
    make_scenario,
    oracle,
)


@pytest.fixture(scope="session")
def historical_snapshot(tmp_path_factory):
    return archive_reference(tmp_path_factory.mktemp("ef02-history") / "ff07f4b")


@pytest.fixture(scope="session")
def golden_cases(historical_snapshot, tmp_path_factory):
    root = tmp_path_factory.mktemp("ef02-artifacts")
    requests = [
        make_scenario(historical_snapshot, root / f"G-{i:02}", i) for i in range(1, 33)
    ]
    # Obtain independent expected results BEFORE executing any new scorer.
    expected = oracle(historical_snapshot, requests)
    assert len(expected) == 32
    assert [i + 1 for i, row in enumerate(expected) if not row["ok"]] == [18, 19, 29]

    # Non-vacuous historical controls: each fixture reaches its named property.
    def evaluation(i):
        return expected[i - 1]["evaluation"]

    def metric(i, name):
        return evaluation(i)["retrieval"]["metrics"][name]

    assert metric(1, "hit_at_5")["value"] is True
    assert metric(2, "hit_at_5")["value"] is False
    assert metric(3, "mrr_at_20")["value"] == 1 / 3
    assert metric(4, "required_coverage_at_ctx")["value"] == 1
    assert metric(5, "required_coverage_at_ctx")["value"] == 2 / 3
    assert metric(6, "full_coverage_at_ctx")["value"] is False
    assert metric(7, "hit_at_5")["value"] is True
    assert metric(8, "full_coverage_at_ctx")["value"] is True
    assert metric(9, "full_coverage_at_ctx")["value"] is True
    assert metric(10, "required_coverage_at_ctx")["value"] == 0
    assert len(evaluation(10)["retrieval"]["supporting_groups"]) == 1
    assert metric(11, "hit_at_5")["value"] is False
    assert len(evaluation(11)["retrieval"]["adversarial_groups"]) == 1
    assert any(
        s["numerator"] > 0
        for s in evaluation(12)["groundedness"]["adversarial_context_spans"]
    )
    assert metric(13, "required_coverage_at_ctx")["value"] == 0
    assert metric(14, "selection_loss")["value"] == 1
    assert metric(15, "selection_loss")["value"] == 0
    assert evaluation(16)["sources"]["doc_precision"]["value"] == 1
    assert evaluation(17)["sources"]["doc_precision"]["value"] == 0
    assert (
        evaluation(20)["groundedness"]["required_facts"][0]["literal_check"]["value"]
        is True
    )
    assert (
        evaluation(21)["groundedness"]["required_facts"][0]["literal_check"]["value"]
        is False
    )
    assert (
        evaluation(22)["answerability"]["undue_refusal"]["status"]
        == "human_review_pending"
    )
    assert evaluation(23)["answerability"]["undue_response"]["value"] is False
    assert (
        evaluation(24)["answerability"]["system_abstention_contract"]["value"] is True
    )
    assert evaluation(25)["answerability"]["system_abstention_status"]["value"] is False
    assert (
        evaluation(25)["answerability"]["semantic_behavior"]["status"]
        == "human_review_pending"
    )
    assert metric(26, "hit_at_5")["status"] == "not_applicable"
    assert evaluation(27)["retrieval"]["context_observed"] is True
    assert metric(27, "required_coverage_at_ctx")["value"] == 0
    assert evaluation(28)["retrieval"]["context_observed"] is False
    assert metric(28, "required_coverage_at_ctx")["status"] == "inconclusive"
    assert metric(30, "selection_loss")["status"] == "inconclusive"
    assert evaluation(30)["retrieval"]["cross_observation_selection_loss"]["value"] == 1
    assert evaluation(31)["retrieval"]["ranking_observed"] is False
    assert canonical_bytes(evaluation(32)) == canonical_bytes(evaluation(1))
    return dict(zip(GOLDEN_IDS, zip(requests, expected, strict=True), strict=True))


@pytest.fixture
def request_payload(golden_cases):
    return copy.deepcopy(golden_cases["G-01"][0])


def assert_equivalent(payload, expected):
    if not expected["ok"]:
        with pytest.raises(client.ScoringProcessError) as failure:
            client.run_scoring(payload)
        assert failure.value.code == expected["code"]
        assert not hasattr(failure.value, "evaluation")
        return None
    actual = client.run_scoring(payload)
    difference = first_difference(expected["evaluation"], actual["evaluation"])
    assert difference is None, difference
    assert canonical_bytes(actual["evaluation"]) == canonical_bytes(
        expected["evaluation"]
    )
    return actual


@pytest.mark.parametrize("identity", GOLDEN_IDS)
def test_golden_complete_evaluation(identity, golden_cases):
    payload, expected = golden_cases[identity]
    actual = assert_equivalent(payload, expected)
    if identity == "G-32":
        again = assert_equivalent(payload, expected)
        assert actual["runtime"]["pid"] != again["runtime"]["pid"]
        assert canonical_bytes(actual["evaluation"]) == canonical_bytes(
            again["evaluation"]
        )


def test_existing_phase_c_fake_observations(historical_snapshot, tmp_path):
    rows = oracle(historical_snapshot, {"mode": "phase_c", "temporary": str(tmp_path)})
    assert len(rows) == 4
    assert {row["comparable"] for row in rows} == {True, False}
    for row in rows:
        expected = row.pop("evaluation")
        row["artifacts"] = artifact_spec(historical_snapshot / "backend/evaluation")
        actual = client.run_scoring(row)
        assert first_difference(expected, actual["evaluation"]) is None
        assert canonical_bytes(expected) == canonical_bytes(actual["evaluation"])


def test_pid_modules_and_environment(request_payload, monkeypatch):
    for key in (
        "DJANGO_SETTINGS_MODULE",
        "DATABASE_URL",
        "OPENAI_API_KEY",
        "PYTHONPATH",
        "EF02_PARENT_TOKEN",
    ):
        monkeypatch.setenv(key, "synthetic-parent-only")
    result = client.run_scoring(request_payload)
    runtime = result["runtime"]
    assert runtime["pid"] != os.getpid()
    assert runtime["prepared_pid"] == runtime["pid"]
    assert runtime["isolated"] == 1
    assert runtime["bytecode_writes_disabled"] is True
    assert runtime["forbidden_modules"] == []
    assert runtime["blocked_operations"] == []
    names = {m["name"] for m in runtime["modules"] if m["loaded"]}
    assert {
        "apps.documents.evaluation.scoring",
        "apps.documents.evaluation.validation",
        "apps.documents.evaluation.extraction",
        "apps.documents.evaluation.contracts",
    } <= names
    assert not any(
        n.split(".")[0] in {"django", "openai", "psycopg", "config"} for n in names
    )
    assert not set(runtime["environment_keys"]) & {
        "DJANGO_SETTINGS_MODULE",
        "DATABASE_URL",
        "OPENAI_API_KEY",
        "PYTHONPATH",
        "EF02_PARENT_TOKEN",
    }
    assert all(not Path(m["origin"]).is_absolute() for m in runtime["modules"])


def test_preparation_only_in_child(request_payload, golden_cases, monkeypatch):
    from apps.documents.evaluation import contracts, scoring

    calls = []

    def forbidden(*args, **kwargs):
        calls.append(os.getpid())
        raise AssertionError("PREPARATION_IN_PARENT_SENTINEL")

    monkeypatch.setattr(contracts, "prepare_case", forbidden)
    monkeypatch.setattr(scoring, "prepare_case", forbidden)
    monkeypatch.setattr(scoring, "prepare_from_artifacts", forbidden)
    actual = assert_equivalent(request_payload, golden_cases["G-01"][1])
    assert actual["runtime"]["prepared_pid"] != os.getpid()
    assert calls == []
    wrong = copy.deepcopy(request_payload)
    wrong["prepared_case"] = {"pretend": "already prepared"}
    with pytest.raises(client.ScoringProcessError, match="invalid_request"):
        client.run_scoring(wrong)


def test_active_parent_state_cannot_change_golden(
    request_payload, golden_cases, monkeypatch, settings
):
    from apps.documents.evaluation import metrics, scoring
    from django.apps import AppConfig

    marker = {"parent_pid": os.getpid()}

    def poisoned(*args, **kwargs):
        return marker

    class PoisonConfig(AppConfig):
        name = "apps.documents"

        def ready(self):
            monkeypatch.setattr(metrics, "evaluate_retrieval", poisoned)
            monkeypatch.setattr(scoring, "evaluate_retrieval", poisoned)

    PoisonConfig("apps.documents", importlib.import_module("apps.documents")).ready()
    settings.CLARUS_RAG_TOP_K = 987
    monkeypatch.setattr(metrics, "EF02_MUTABLE", marker, raising=False)
    extra = ModuleType("ef02_parent_only_module")
    monkeypatch.setitem(sys.modules, extra.__name__, extra)
    monkeypatch.setitem(sys.path_importer_cache, "ef02-parent-only", marker)
    logger = logging.getLogger("ef02-parent-only")
    logger.setLevel(logging.CRITICAL)
    try:
        # Verify the attacks really exist, before testing independence.
        assert metrics.evaluate_retrieval(None, ranking=None, context=None) is marker
        assert scoring.evaluate_retrieval(None, ranking=None, context=None) is marker
        assert metrics.EF02_MUTABLE["parent_pid"] == os.getpid()
        assert settings.CLARUS_RAG_TOP_K == 987
        assert sys.modules[extra.__name__] is extra
        assert sys.path_importer_cache["ef02-parent-only"] is marker
        assert logger.level == logging.CRITICAL
        result = assert_equivalent(request_payload, golden_cases["G-01"][1])
        assert extra.__name__ not in {m["name"] for m in result["runtime"]["modules"]}
    finally:
        logger.setLevel(logging.NOTSET)


def worker_copy(tmp_path, monkeypatch, injection):
    """Modify only a disposable worker package, never the worktree/oracle."""
    backend = tmp_path / "worker/backend"
    package = backend / "apps/documents/evaluation"
    shutil.copytree(
        ROOT / "backend/apps/documents/evaluation",
        package,
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    for name in (
        "apps/__init__.py",
        "apps/documents/__init__.py",
        "apps/documents/chunking.py",
    ):
        target = backend / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / "backend" / name, target)
    scoring = package / "scoring.py"
    text = scoring.read_text(encoding="utf-8")
    needle = "def score_request(payload, prepared):\n"
    assert text.count(needle) == 1
    text = text.replace(
        needle,
        needle + "".join("    " + line + "\n" for line in injection.splitlines()),
    )
    scoring.write_text(text, encoding="utf-8")
    original = client._command
    monkeypatch.setattr(
        client,
        "_command",
        lambda executable, cache: (
            original(executable, cache)[:-1] + [str(package / "scoring_process.py")]
        ),
    )
    return package


@pytest.mark.parametrize("module", ["django", "openai", "psycopg", "django.db.models"])
def test_prohibited_module_is_detected(module, request_payload, tmp_path, monkeypatch):
    worker_copy(tmp_path, monkeypatch, "import " + module)
    with pytest.raises(client.ScoringProcessError) as caught:
        client.run_scoring(request_payload)
    error = caught.value
    assert error.code == "operational_boundary_violated"
    assert module in error.runtime["forbidden_modules"]
    # Actual module execution/loading, not an AST match or an unexercised fixture.
    root = module.split(".")[0]
    assert any(
        m["name"] == root and m["loaded"] and m["origin"].endswith("__init__.py")
        for m in error.runtime["modules"]
    )


def test_late_import_removed_from_modules_still_detected(
    request_payload, tmp_path, monkeypatch
):
    worker_copy(
        tmp_path, monkeypatch, "import django\nimport sys\ndel sys.modules['django']"
    )
    with pytest.raises(client.ScoringProcessError) as caught:
        client.run_scoring(request_payload)
    assert "django" in caught.value.runtime["forbidden_modules"]
    assert "django" in caught.value.runtime["import_events"]
    assert any(
        m["name"] == "django" and not m["loaded"]
        for m in caught.value.runtime["modules"]
    )


@pytest.mark.parametrize(
    "attack,event",
    [
        (
            "import socket\nsocket.create_connection(('192.0.2.1', 9))",
            "socket.getaddrinfo",
        ),
        ("import sqlite3\nsqlite3.connect(':memory:')", "sqlite3.connect"),
    ],
)
def test_operational_access_is_blocked(
    attack, event, request_payload, tmp_path, monkeypatch
):
    worker_copy(tmp_path, monkeypatch, attack)
    with pytest.raises(client.ScoringProcessError) as caught:
        client.run_scoring(request_payload)
    assert caught.value.code == "operational_boundary_violated"
    assert event in caught.value.runtime["blocked_operations"]
    assert not hasattr(caught.value, "evaluation")


def fake_command(tmp_path, monkeypatch, body):
    script = tmp_path / "fake_child.py"
    script.write_text(body, encoding="utf-8")
    monkeypatch.setattr(
        client,
        "_command",
        lambda executable, cache: [
            getattr(sys, "_base_executable", sys.executable),
            "-I",
            "-B",
            str(script),
        ],
    )


@pytest.mark.parametrize(
    "mode,code",
    [
        ("startup", "start_failed"),
        ("exit", "nonzero_exit"),
        ("abrupt", "nonzero_exit"),
        ("timeout", "timeout"),
        ("empty", "empty_output"),
        ("malformed", "invalid_output"),
        ("partial", "invalid_output"),
        ("type", "invalid_output"),
        ("missing", "invalid_output"),
        ("large", "output_too_large"),
        ("stderr", "output_too_large"),
    ],
)
def test_process_failures_never_fallback(
    mode, code, request_payload, tmp_path, monkeypatch
):
    from apps.documents.evaluation import scoring

    calls = []

    def sentinel(*args, **kwargs):
        calls.append("fallback")
        raise AssertionError("IN_PROCESS_FALLBACK_SENTINEL")

    monkeypatch.setattr(scoring, "score", sentinel)
    monkeypatch.setattr(scoring, "score_request", sentinel)
    bodies = {
        "exit": "raise SystemExit(7)",
        "abrupt": "import os; os._exit(3)",
        "timeout": "import time; time.sleep(20)",
        "empty": "pass",
        "malformed": "print('MALFORMED SYNTHETIC OUTPUT')",
        "partial": "print('{\"ok\":true')",
        "type": "print('[]')",
        "missing": "print('{\"ok\":true}')",
        "large": "import sys;sys.stdout.buffer.write(b'x'*5000000)",
        "stderr": "import sys;sys.stderr.buffer.write(b'x'*1000000)",
    }
    options = {"timeout": 1 if mode == "timeout" else 30}
    if mode == "startup":
        options["python_executable"] = str(tmp_path / "python-does-not-exist")
    else:
        fake_command(tmp_path, monkeypatch, bodies[mode])
    processes = []
    original = subprocess.Popen

    def remember(*args, **kwargs):
        process = original(*args, **kwargs)
        processes.append(process)
        return process

    monkeypatch.setattr(subprocess, "Popen", remember)
    with pytest.raises(client.ScoringProcessError) as caught:
        client.run_scoring(request_payload, **options)
    assert caught.value.code == code
    assert not hasattr(caught.value, "evaluation")
    assert calls == []
    assert all(p.poll() is not None for p in processes)


def test_internal_scorer_error_is_sanitized(request_payload, tmp_path, monkeypatch):
    worker_copy(
        tmp_path, monkeypatch, "raise RuntimeError('SYNTHETIC-PRIVATE-CONTENT')"
    )
    with pytest.raises(client.ScoringProcessError) as caught:
        client.run_scoring(request_payload)
    assert caught.value.code == "scoring_failed"
    assert caught.value.phase == "scoring"
    assert "SYNTHETIC-PRIVATE-CONTENT" not in str(caught.value)
    assert not hasattr(caught.value, "evaluation")


@pytest.mark.parametrize(
    "field", ["ranking_rows", "context_rows", "source_rows", "response"]
)
def test_absent_is_not_empty(field, request_payload, historical_snapshot):
    present = copy.deepcopy(request_payload)
    absent = copy.deepcopy(request_payload)
    present[field] = {"status": "answered", "text": ""} if field == "response" else []
    absent[field] = None
    # Keep context and sources consistent without inferring one from the other.
    if field in {"context_rows", "source_rows"}:
        present["context_rows"] = present["source_rows"] = []
        absent["context_rows"] = absent["source_rows"] = None
    expected = oracle(historical_snapshot, [present, absent])
    a = assert_equivalent(present, expected[0])
    b = assert_equivalent(absent, expected[1])
    assert canonical_bytes(a["evaluation"]) != canonical_bytes(b["evaluation"])


@pytest.mark.parametrize(
    "canonical",
    ["Synthetic insufficient answer A.", "Different synthetic canonical B!"],
)
def test_explicit_constant_reaches_child(
    canonical, request_payload, historical_snapshot
):
    request_payload["insufficiency_answer"] = canonical
    request_payload["response"] = {
        "status": "answered",
        "text": canonical,
        "generation_performed": True,
    }
    expected = oracle(historical_snapshot, [request_payload])[0]
    actual = assert_equivalent(request_payload, expected)
    assert (
        actual["evaluation"]["answerability"]["canonical_insufficiency_literal"][
            "value"
        ]
        is True
    )
    request_payload["insufficiency_answer"] = canonical + " changed"
    changed = oracle(historical_snapshot, [request_payload])[0]
    actual = assert_equivalent(request_payload, changed)
    assert (
        actual["evaluation"]["answerability"]["canonical_insufficiency_literal"][
            "value"
        ]
        is False
    )


@pytest.mark.parametrize(
    "name", ["comparable", "ranking_rows", "insufficiency_answer", "artifacts"]
)
def test_missing_protocol_field_rejected(name, request_payload):
    del request_payload[name]
    with pytest.raises(client.ScoringProcessError, match="invalid_request"):
        client.run_scoring(request_payload)


def test_limits_no_pickle_and_artifact_incompatibility(request_payload, tmp_path):
    with pytest.raises(client.ScoringProcessError, match="input_too_large"):
        client.run_scoring(request_payload, input_limit=1)
    with pytest.raises(client.ScoringProcessError, match="output_too_large"):
        client.run_scoring(request_payload, output_limit=64)
    wrong = copy.deepcopy(request_payload)
    wrong["response"] = lambda: None
    with pytest.raises(client.ScoringProcessError, match="invalid_request"):
        client.run_scoring(wrong)
    wrong = copy.deepcopy(request_payload)
    wrong["artifacts"]["dataset_ref"]["dataset_digest"] = "0" * 64
    with pytest.raises(client.ScoringProcessError, match="artifact_identity_mismatch"):
        client.run_scoring(wrong)
    wrong = copy.deepcopy(request_payload)
    wrong["artifacts"]["manifest"] = "../escape.json"
    with pytest.raises(client.ScoringProcessError):
        client.run_scoring(wrong)


def test_stale_bytecode_not_used(request_payload, golden_cases, tmp_path, monkeypatch):
    import py_compile

    package = worker_copy(tmp_path, monkeypatch, "")
    source = package / "scoring.py"
    good = source.read_bytes()
    bad = b"from .scoring_protocol import ProtocolError\nraise ProtocolError('stale_bytecode_exercised')\n"
    source.write_bytes(bad)
    # Unchecked-hash pyc would be accepted without the fresh cache directory.
    py_compile.compile(
        str(source),
        doraise=True,
        invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH,
    )
    source.write_bytes(good)
    assert list((package / "__pycache__").glob("scoring.*.pyc"))
    controlled_command = client._command

    def reuse_old_cache(executable, cache):
        command = controlled_command(executable, cache)
        index = next(
            i for i, value in enumerate(command) if value.startswith("pycache_prefix=")
        )
        del command[index - 1 : index + 1]
        return command

    # Positive attack control: this cache really executes without the fresh prefix,
    # even with -B. The actual executor must execute the restored source instead.
    with monkeypatch.context() as unsafe:
        unsafe.setattr(client, "_command", reuse_old_cache)
        with pytest.raises(
            client.ScoringProcessError, match="stale_bytecode_exercised"
        ):
            client.run_scoring(request_payload)
    assert_equivalent(request_payload, golden_cases["G-01"][1])


def test_duplicate_source_chunks_historical_error(request_payload, historical_snapshot):
    request_payload["source_rows"][0]["chunk_ids"] *= 2
    expected = oracle(historical_snapshot, [request_payload])[0]
    assert expected == {"ok": False, "code": "invalid_context"}
    assert_equivalent(request_payload, expected)


@pytest.mark.parametrize("target", ["postgresql", "openai"])
def test_fake_operational_clients_are_actually_called(
    target, request_payload, tmp_path, monkeypatch
):
    if target == "postgresql":
        injection = (
            "import psycopg\nimport sys\n"
            "def fake_connect(*args, **kwargs):\n"
            "    sys.audit('socket.connect', None, ('192.0.2.1', 5432))\n"
            "psycopg.connect = fake_connect\npsycopg.connect('synthetic-dsn')"
        )
    else:
        injection = (
            "import openai\nimport sys\n"
            "class FakeClient:\n"
            "    def __init__(self):\n"
            "        sys.audit('socket.connect', None, ('192.0.2.1', 443))\n"
            "openai.OpenAI = FakeClient\nopenai.OpenAI()"
        )
    worker_copy(tmp_path, monkeypatch, injection)
    with pytest.raises(client.ScoringProcessError) as caught:
        client.run_scoring(request_payload)
    assert caught.value.code == "operational_boundary_violated"
    # The event is emitted only INSIDE the fake connection/client call. No real I/O.
    assert "socket.connect" in caught.value.runtime["blocked_operations"]


@pytest.mark.parametrize(
    "damage",
    ["pid", "family", "metric", "result", "type", "metric_type", "status_missing"],
)
def test_partial_success_is_never_accepted(damage, request_payload, monkeypatch):
    from apps.documents.evaluation.scoring_protocol import encode

    valid = client.run_scoring(request_payload)
    child_pid = valid["runtime"]["pid"]
    if damage == "pid":
        valid["runtime"]["pid"] = os.getpid()
        valid["runtime"]["prepared_pid"] = os.getpid()
        child_pid = os.getpid()
    elif damage == "family":
        del valid["evaluation"]["groundedness"]
    elif damage == "metric":
        del valid["evaluation"]["retrieval"]["metrics"]["mrr_at_20"]
    elif damage == "result":
        del valid["evaluation"]["retrieval"]["metrics"]["hit_at_5"]["value"]
    elif damage == "metric_type":
        valid["evaluation"]["retrieval"]["metrics"]["hit_at_5"] = "invalid metric"
    elif damage == "status_missing":
        del valid["evaluation"]["retrieval"]["metrics"]["hit_at_5"]["status"]
    else:
        valid["evaluation"]["retrieval"] = []
    monkeypatch.setattr(
        client, "_exchange", lambda *args, **kwargs: (encode(valid), child_pid)
    )
    with pytest.raises(client.ScoringProcessError, match="invalid_output"):
        client.run_scoring(request_payload)


@pytest.mark.parametrize(
    "wire",
    [
        b"not-json",
        b'{"x":1,"x":2}',
        b'{"x":NaN}',
        b'{"x":1e999}',
        b'{"x":"\\ud800"}',
        b"\x80\x04pickle-is-not-json",
        b'{"callable":"os.system"}',
    ],
)
def test_worker_rejects_malformed_wire(wire, tmp_path):
    from apps.documents.evaluation.scoring_protocol import decode

    process = subprocess.run(
        client._command(sys.executable, tmp_path / "cache"),
        input=wire,
        capture_output=True,
        env=client._environment(str(tmp_path)),
        cwd=tmp_path,
        timeout=30,
    )
    assert process.returncode == 0
    reply = decode(process.stdout)
    assert reply["ok"] is False
    assert "evaluation" not in reply
    assert reply["error"]["phase"] == "protocol"
    assert reply["runtime"]["prepared_pid"] is None


def test_artifacts_and_inputs_unchanged(request_payload, golden_cases):
    import hashlib

    root = Path(request_payload["artifacts"]["root"])

    def inventory():
        return {
            p.relative_to(root): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob("*")
            if p.is_file()
        }

    before = inventory()
    payload_before = copy.deepcopy(request_payload)
    assert_equivalent(request_payload, golden_cases["G-01"][1])
    assert request_payload == payload_before
    assert inventory() == before


def test_worker_rejects_oversized_input_before_preparation(tmp_path):
    from apps.documents.evaluation.scoring_protocol import INPUT_LIMIT, decode

    process = subprocess.run(
        client._command(sys.executable, tmp_path / "cache"),
        input=b" " * (INPUT_LIMIT + 2),
        capture_output=True,
        env=client._environment(str(tmp_path)),
        cwd=tmp_path,
        timeout=30,
    )
    assert process.returncode == 0
    reply = decode(process.stdout)
    assert reply["ok"] is False
    assert reply["error"]["code"] == "input_too_large"
    assert reply["runtime"]["prepared_pid"] is None
    assert "evaluation" not in reply


def test_real_orm_cursor_with_fake_connection_is_detected(
    request_payload, tmp_path, monkeypatch
):
    worker_copy(
        tmp_path,
        monkeypatch,
        "from django.conf import settings\n"
        "settings.configure(USE_TZ=False)\n"
        "from django.db.backends.postgresql.base import DatabaseWrapper\n"
        "import sys\n"
        "def fake_connection(self):\n"
        "    sys.audit('socket.connect', None, ('192.0.2.1', 5432))\n"
        "DatabaseWrapper.ensure_connection = fake_connection\n"
        "DatabaseWrapper({'NAME': 'synthetic', 'TIME_ZONE': None, 'OPTIONS': {}}, alias='ef02').cursor()",
    )
    with pytest.raises(client.ScoringProcessError) as caught:
        client.run_scoring(request_payload)
    assert caught.value.code == "operational_boundary_violated"
    # Emitted inside the substituted connection reached by the actual ORM cursor.
    assert "socket.connect" in caught.value.runtime["blocked_operations"]
    assert (
        "django.db.backends.postgresql.base"
        in caught.value.runtime["forbidden_modules"]
    )
