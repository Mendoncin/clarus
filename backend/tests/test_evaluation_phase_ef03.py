"""E-F03 actual child, real Git sources and isolated provenance guards."""

import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest
from apps.documents.evaluation import scorer_identity as identity
from apps.documents.evaluation import scorer_identity_source as source
from apps.documents.evaluation import scoring_client as client
from apps.documents.evaluation.digests import canonical_bytes

from .ef02_support import first_difference, oracle
from .ef03_support import (
    DEPENDENCIES,
    clean_source,
    clone,
    commit,
    git,
    payload_fixture,
    run_at,
)


@pytest.fixture(scope="session")
def ef03_payload(tmp_path_factory):
    return payload_fixture(tmp_path_factory.mktemp("ef03-artifacts"))


@pytest.fixture(scope="session")
def ef03_clean(tmp_path_factory):
    return clean_source(tmp_path_factory.mktemp("ef03-source") / "A")


@pytest.fixture(scope="session")
def ef03_baseline(ef03_clean, ef03_payload):
    patch = pytest.MonkeyPatch()
    try:
        result = run_at(ef03_clean, ef03_payload[0], patch)
        print(
            "EF03_IDENTITY",
            json.dumps(
                {
                    "fingerprint": result["identity"]["fingerprint"],
                    "integrity": result["identity"]["integrity"],
                    "modules": len(result["identity"]["runtime_inventory"]),
                    "dependencies": [
                        {"name": d["name"], "version": d["version"], "role": d["role"]}
                        for d in result["identity"]["manifest"]["external_dependencies"]
                    ],
                },
                sort_keys=True,
            ),
        )
        return result
    finally:
        patch.undo()


def reseal(value):
    value["fingerprint"] = identity.digest(value["manifest"])
    value["evidence_digest"] = identity.digest(
        {k: v for k, v in value.items() if k != "evidence_digest"}
    )
    return value


def test_clean_actual_child_verified(ef03_clean, ef03_baseline):
    result = ef03_baseline
    assert result["identity"]["integrity"] == {"status": "VERIFIED", "issues": []}, (
        result["identity"]["integrity"]
    )
    assert identity.verify_identity(result["identity"], ef03_clean, DEPENDENCIES) == {
        "status": "VERIFIED",
        "issues": [],
    }
    assert result["runtime"]["pid"] == result["runtime"]["prepared_pid"]
    assert result["runtime"]["forbidden_modules"] == []
    assert "fingerprint" not in result["evaluation"]
    observed = result["identity"]["runtime_inventory"]
    assert any(
        r["name"] == "apps.documents.evaluation.scoring" and r["executed"]
        for r in observed
    )
    assert any(
        r["name"] == "apps.documents" and r["origin"].endswith("/__init__.py")
        for r in observed
    )
    dependencies = {
        d["name"]: d for d in result["identity"]["manifest"]["external_dependencies"]
    }
    assert set(dependencies) == identity.DISTRIBUTIONS
    assert dependencies["lxml"]["role"] == "transitive"
    assert dependencies["typing-extensions"]["role"] == "transitive"


def test_pid_checkout_and_irrelevant_commit(
    ef03_clean, ef03_baseline, ef03_payload, tmp_path, monkeypatch
):
    other = clone(ef03_clean, tmp_path / "B")
    (other / "README.md").write_text("Irrelevant documentation change.\n")
    (other / "backend/apps/documents/admin.py").write_text("UNUSED = 'different'\n")
    commit(other, "B: irrelevant Django and documentation")
    result = run_at(other, ef03_payload[0], monkeypatch)
    assert result["runtime"]["pid"] != ef03_baseline["runtime"]["pid"]
    assert result["identity"]["integrity"]["status"] == "VERIFIED", result["identity"][
        "integrity"
    ]
    assert (
        result["identity"]["provenance"]["commit"]
        != ef03_baseline["identity"]["provenance"]["commit"]
    )
    assert result["identity"]["fingerprint"] == ef03_baseline["identity"]["fingerprint"]
    assert result["evaluation"] == ef03_baseline["evaluation"]


@pytest.mark.parametrize(
    "relative",
    [
        "metrics.py",
        "grounding.py",
        "answerability.py",
        "contracts.py",
        "extraction.py",
        "__init__.py",
    ],
)
def test_relevant_committed_and_dirty_source(
    relative, ef03_clean, ef03_baseline, ef03_payload, tmp_path, monkeypatch
):
    other = clone(ef03_clean, tmp_path / "changed")
    path = other / "backend/apps/documents/evaluation" / relative
    path.write_bytes(path.read_bytes() + b"\n# EF03 relevant source changed.\n")
    dirty = run_at(other, ef03_payload[0], monkeypatch)
    assert dirty["identity"]["integrity"]["status"] == "UNVERIFIED"
    assert "code_dirty" in dirty["identity"]["integrity"]["issues"]
    assert dirty["evaluation"] == ef03_baseline["evaluation"]
    commit(other, "C/E: relevant source or initializer")
    clean = run_at(other, ef03_payload[0], monkeypatch)
    assert clean["identity"]["integrity"]["status"] == "VERIFIED", clean["identity"][
        "integrity"
    ]
    assert clean["identity"]["fingerprint"] != ef03_baseline["identity"]["fingerprint"]


def test_cross_commit_forgery_hits_git_guard_only(
    ef03_clean, ef03_baseline, tmp_path, monkeypatch
):
    other = clone(ef03_clean, tmp_path / "C")
    path = other / "backend/apps/documents/evaluation/metrics.py"
    path.write_bytes(path.read_bytes() + b"\n# C: provenance difference.\n")
    commit_c = commit(other, "C: relevant provenance bytes")
    git(ef03_clean, "fetch", "--quiet", str(other), "HEAD")
    claimed = copy.deepcopy(ef03_baseline["identity"])
    claimed["provenance"]["commit"] = commit_c
    reseal(claimed)
    result = identity.verify_identity(claimed, ef03_clean, DEPENDENCIES)
    assert result == {"status": "UNVERIFIED", "issues": ["git_source_mismatch"]}, result
    # Only this guard neutralized: every other precondition remains legitimate.
    monkeypatch.setattr(identity, "corroborate_git", lambda *args: [])
    assert (
        identity.verify_identity(claimed, ef03_clean, DEPENDENCIES)["status"]
        == "VERIFIED"
    )


@pytest.mark.parametrize("removed", [False, True])
def test_new_indirect_module_and_removed_import(
    removed, ef03_clean, ef03_payload, tmp_path, monkeypatch
):
    other = clone(ef03_clean, tmp_path / "D")
    folder = other / "backend/apps/documents/evaluation"
    (folder / "ef03_unknown.py").write_text("EXERCISED = 'EF03'\n")
    initializer = folder / "__init__.py"
    initializer.write_text(
        "from . import ef03_unknown\nassert ef03_unknown.EXERCISED == 'EF03'\n"
        + ("import sys\ndel sys.modules[ef03_unknown.__name__]\n" if removed else "")
    )
    commit(other, "D: actual indirect module")
    result = run_at(other, ef03_payload[0], monkeypatch)
    row = next(
        r
        for r in result["identity"]["runtime_inventory"]
        if r["name"].endswith(".ef03_unknown")
    )
    assert row["executed"] and row["sha256"]
    assert row["loaded"] is not removed
    assert row["category"] == "unknown"
    assert "runtime_component_unknown" in result["identity"]["integrity"]["issues"]
    assert result["identity"]["integrity"]["status"] == "UNVERIFIED"


@pytest.mark.parametrize(
    "field,value",
    [
        ("python_version", "0.0 incompatible"),
        ("python_implementation", "OtherPython"),
        ("unicode_version", "0.0"),
    ],
)
def test_environment_is_fingerprinted_and_corroborated(
    field, value, ef03_clean, ef03_baseline
):
    forged = copy.deepcopy(ef03_baseline["identity"])
    forged["manifest"]["environment"][field] = value
    reseal(forged)
    assert forged["fingerprint"] != ef03_baseline["identity"]["fingerprint"]
    assert (
        "environment_mismatch"
        in identity.verify_identity(forged, ef03_clean, DEPENDENCIES)["issues"]
    )


@pytest.mark.parametrize(
    "damage",
    [
        "root",
        "component",
        "partial",
        "origin",
        "inventory",
        "dependency",
        "transitive",
        "contradiction",
        "legacy",
    ],
)
def test_identity_adulteration(damage, ef03_clean, ef03_baseline):
    forged = copy.deepcopy(ef03_baseline["identity"])
    if damage == "root":
        forged["fingerprint"] = "0" * 64
    elif damage == "component":
        forged["manifest"]["local_components"][0]["sha256"] = "0" * 64
    elif damage == "partial":
        forged["manifest"]["local_components"].pop()
    elif damage == "origin":
        row = next(r for r in forged["runtime_inventory"] if r["category"] == "local")
        row["origin"] = "unknown/no-such-source.py"
    elif damage == "inventory":
        forged["runtime_inventory"] = [
            r
            for r in forged["runtime_inventory"]
            if r["name"] != "apps.documents.evaluation.scoring"
        ]
    elif damage in {"dependency", "transitive"}:
        name = "pypdf" if damage == "dependency" else "lxml"
        next(
            d for d in forged["manifest"]["external_dependencies"] if d["name"] == name
        )["version"] = "0.0"
    elif damage == "contradiction":
        forged["integrity"]["issues"] = ["git_unavailable"]
    else:
        forged["contract"] = "legacy.in-django/1"
    if damage != "root":
        reseal(forged)
    try:
        result = identity.verify_identity(forged, ef03_clean, DEPENDENCIES)
    except ValueError:
        return
    assert result["status"] == "UNVERIFIED", (damage, result)


def test_line_endings_only_when_git_proves_checkout(
    ef03_clean, ef03_baseline, ef03_payload, tmp_path, monkeypatch
):
    other = clone(ef03_clean, tmp_path / "CRLF")
    git(other, "config", "core.autocrlf", "true")
    for relative in source.LOCAL_FILES:
        path = other / relative
        path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    context = source.source_context(other)
    assert context["issues"] == [], context["issues"]
    result = run_at(other, ef03_payload[0], monkeypatch)
    assert result["identity"]["integrity"]["status"] == "VERIFIED", result["identity"][
        "integrity"
    ]
    assert result["identity"]["fingerprint"] == ef03_baseline["identity"]["fingerprint"]
    git(other, "config", "core.autocrlf", "false")
    assert "code_dirty" in source.source_context(other)["issues"]


def canary_case(ef03_payload):
    """Manifest canary in context; historical ff07f4b evaluation as oracle."""
    payload, historical = ef03_payload
    payload = copy.deepcopy(payload)
    artifacts = Path(payload["artifacts"]["root"])
    manifest = json.loads(
        (artifacts / payload["artifacts"]["manifest"]).read_text(encoding="utf-8")
    )
    doc = next(d for d in manifest["documents"] if "canary" in d)
    from apps.documents.evaluation.extraction import extract_text

    text = extract_text(
        (artifacts / "corpus/v1" / doc["path"]).read_bytes(), doc["format"]
    )
    start = text.index(doc["canary"]["text"])
    row = {
        "document_key": doc["document_key"],
        "start": start,
        "end": start + len(doc["canary"]["text"]),
        "text": doc["canary"]["text"],
        "chunk_id": 91,
        "rank": None,
    }
    payload["ranking_rows"] = payload["context_rows"] = [row]
    payload["source_rows"] = [
        {
            "document_key": doc["document_key"],
            "assistant_key": doc["assistant_key"],
            "institution_key": manifest["institution"]["institution_key"],
            "chunk_ids": [91],
        }
    ]
    expected = oracle(historical, [payload])[0]
    assert expected["ok"], expected
    assert any(
        s["numerator"] > 0
        for s in expected["evaluation"]["groundedness"]["adversarial_context_spans"]
    )
    # No current/other case declares this canary: catalog contribution is unique.
    dataset = json.loads(
        (artifacts / payload["artifacts"]["dataset"]).read_text(encoding="utf-8")
    )
    assert not any(
        g["role"] == "adversarial"
        and any(a["quote"] == doc["canary"]["text"] for a in g["any_of"])
        for c in dataset["cases"]
        for g in c["evidence_requirements"]
    )
    return payload, expected, doc


def test_global_canary_x9_historical_golden(
    ef03_clean, ef03_payload, tmp_path, monkeypatch
):
    payload, expected, doc = canary_case(ef03_payload)
    actual = run_at(ef03_clean, payload, monkeypatch)
    assert first_difference(expected["evaluation"], actual["evaluation"]) is None
    # Behavioral removal: canaries stripped from the effective PreparedCase.
    other = clone(ef03_clean, tmp_path / "X9")
    scorer = other / "backend/apps/documents/evaluation/scoring.py"
    code = scorer.read_text()
    needle = "    return prepared, os.getpid()"
    assert code.count(needle) == 1
    removal = """    from dataclasses import replace
    canary_anchors = {Anchor(d["document_key"], *resolve_anchor(texts[d["document_key"]], d["canary"]["text"])) for d in manifest["documents"] if "canary" in d}
    prepared = replace(prepared, adversarial_spans=tuple(a for a in prepared.adversarial_spans if a not in canary_anchors))
"""
    scorer.write_text(code.replace(needle, removal + needle, 1))
    mutant = run_at(other, payload, monkeypatch)
    assert canonical_bytes(expected["evaluation"]) != canonical_bytes(
        mutant["evaluation"]
    )
    difference = first_difference(expected["evaluation"], mutant["evaluation"])
    assert difference.startswith("evaluation.groundedness.adversarial_context_spans"), (
        difference
    )

    def anchors(evaluation):
        return {
            (s["anchor"]["document_key"], s["anchor"]["start"], s["anchor"]["end"])
            for s in evaluation["groundedness"]["adversarial_context_spans"]
        }

    # Exactly the canary anchor disappears; it was in context in the oracle.
    context = payload["context_rows"][0]
    canary = (doc["document_key"], context["start"], context["end"])
    assert canary in anchors(expected["evaluation"]) - anchors(mutant["evaluation"])
    assert anchors(mutant["evaluation"]) < anchors(expected["evaluation"])


def test_x9_original_mutant_is_equivalent(
    ef03_clean, ef03_payload, tmp_path, monkeypatch
):
    """E-F02 X9 disables only scoring.py's canary insertion.

    prepare_case re-adds every manifest canary, and artifact validation has
    already resolved them, so X9 is equivalent on every reachable input: no
    golden can kill it. Recorded as equivalent, not as resolved by a test.
    """
    payload, expected, _ = canary_case(ef03_payload)
    other = clone(ef03_clean, tmp_path / "X9-original")
    scorer = other / "backend/apps/documents/evaluation/scoring.py"
    code = scorer.read_text()
    needle = '        if "canary" in document:'
    assert code.count(needle) == 1
    scorer.write_text(code.replace(needle, "        if False:"))
    mutant = run_at(other, payload, monkeypatch)
    assert first_difference(expected["evaluation"], mutant["evaluation"]) is None
    plain = run_at(other, ef03_payload[0], monkeypatch)
    legitimate = run_at(ef03_clean, ef03_payload[0], monkeypatch)
    assert first_difference(legitimate["evaluation"], plain["evaluation"]) is None


def test_inventory_order_does_not_change_fingerprint(ef03_clean, ef03_baseline):
    reordered = copy.deepcopy(ef03_baseline["identity"])
    reordered["runtime_inventory"].reverse()
    reseal(reordered)
    # The environment's stdlib components are a canonical list, not wire order.
    assert reordered["fingerprint"] == ef03_baseline["identity"]["fingerprint"]
    rows = reordered["runtime_inventory"]
    external, ownership, issues = identity.external_dependencies(DEPENDENCIES)
    assert issues == [] and external
    assert (
        identity.verify_inventory(
            rows,
            reordered["provenance"]["components"],
            ef03_clean,
            DEPENDENCIES,
            ownership,
        )
        == []
    )


@pytest.mark.parametrize(
    "ancestor", ["backend/apps/__init__.py", "backend/apps/documents/__init__.py"]
)
def test_ancestor_initializer_is_relevant(
    ancestor, ef03_clean, ef03_baseline, ef03_payload, tmp_path, monkeypatch
):
    other = clone(ef03_clean, tmp_path / "E-ancestor")
    path = other / ancestor
    path.write_bytes(path.read_bytes() + b"\nANCESTOR_EF03 = True\n")
    commit(other, "E: ancestor initializer")
    actual = run_at(other, ef03_payload[0], monkeypatch)
    assert actual["identity"]["integrity"]["status"] == "VERIFIED", actual["identity"][
        "integrity"
    ]
    assert actual["identity"]["fingerprint"] != ef03_baseline["identity"]["fingerprint"]


@pytest.mark.parametrize(
    "attack", ["untracked", "dynamic", "shadow", "unknown-origin", "missing"]
)
def test_actual_unknown_sources(
    attack, ef03_clean, ef03_payload, tmp_path, monkeypatch
):
    other = clone(ef03_clean, tmp_path / attack)
    folder = other / "backend/apps/documents/evaluation"
    if attack in {"untracked", "dynamic"}:
        (other / "backend/ef03_extra.py").write_text("VALUE = 73\n")
        code = "import importlib\nname = 'ef03_extra'\nextra = importlib.import_module(name)\nassert extra.VALUE == 73\n"
        (folder / "__init__.py").write_text(code)
        if attack == "dynamic":
            commit(other, "D: dynamic actual dependency")
    elif attack == "shadow":
        (folder / "__init__.py").write_text(
            "import sys, types\nfrom . import spans\nshadow = types.ModuleType('apps.documents.evaluation.ef03_shadow')\nshadow.__file__ = spans.__file__\nsys.modules[shadow.__name__] = shadow\n"
        )
        commit(other, "D: actual shadow module")
    elif attack == "unknown-origin":
        (folder / "__init__.py").write_text(
            "import sys, types\nunknown = types.ModuleType('ef03_no_origin')\nsys.modules[unknown.__name__] = unknown\n"
        )
        commit(other, "D: actual originless module")
    else:
        (other / "backend/apps/__init__.py").unlink()
    actual = run_at(other, ef03_payload[0], monkeypatch)
    assert actual["identity"]["integrity"]["status"] == "UNVERIFIED"
    issues = actual["identity"]["integrity"]["issues"]
    if attack == "dynamic":
        assert "dynamic_import_unresolved" in issues
    elif attack == "shadow":
        assert "runtime_origin_shadowed" in issues
    elif attack == "missing":
        assert "source_missing" in issues
    else:
        assert "runtime_component_unknown" in issues


HIDDEN_EXECUTION = {
    # Import in a thread (outside the per-thread profile), then removed.
    "thread-transient": (
        "import sys, threading\n"
        "def work():\n"
        "    sys.path.insert(0, OUTSIDE)\n"
        "    import ef03_hidden\n"
        "    assert ef03_hidden.HIDDEN == 7\n"
        "    del sys.modules['ef03_hidden']\n"
        "    sys.path.remove(OUTSIDE)\n"
        "thread = threading.Thread(target=work)\n"
        "thread.start()\n"
        "thread.join()\n",
        "runtime_execution_unobserved",
    ),
    # Loader execution in a thread, never registered in sys.modules.
    "thread-exec-module": (
        "import threading, importlib.util\n"
        "def work():\n"
        "    spec = importlib.util.spec_from_file_location('ef03_hidden', OUTSIDE + '/ef03_hidden.py')\n"
        "    module = importlib.util.module_from_spec(spec)\n"
        "    spec.loader.exec_module(module)\n"
        "    assert module.HIDDEN == 7\n"
        "thread = threading.Thread(target=work)\n"
        "thread.start()\n"
        "thread.join()\n",
        "runtime_execution_unobserved",
    ),
    # Outside source executed under an already verified stdlib name.
    "stdlib-name-exec": (
        "source = open(OUTSIDE + '/ef03_hidden.py').read()\n"
        "scope = {'__name__': 'json'}\n"
        "exec(compile(source, '<outside>', 'exec'), scope)\n"
        "assert scope['HIDDEN'] == 7\n",
        "runtime_stdlib_code_mismatch",
    ),
    # Function object built from outside code, with stdlib globals.
    "function-object": (
        "import json, types\n"
        "source = open(OUTSIDE + '/ef03_hidden.py').read() + chr(10) + 'def f():' + chr(10) + '    return HIDDEN' + chr(10)\n"
        "code = [c for c in compile(source, '<o>', 'exec').co_consts if hasattr(c, 'co_code')][0]\n"
        "assert types.FunctionType(code, {'HIDDEN': 7, '__name__': 'json'})() == 7\n",
        "runtime_execution_unobserved",
    ),
    # Non-module code object executed directly.
    "code-object-exec": (
        "source = 'def f():' + chr(10) + '    return 7' + chr(10)\n"
        "code = [c for c in compile(source, '<o>', 'exec').co_consts if hasattr(c, 'co_code')][0]\n"
        "exec(code, {'__name__': 'json'})\n",
        "runtime_execution_unobserved",
    ),
    "native-library": (
        "import ctypes, sys\n"
        "ctypes.CDLL('kernel32' if sys.platform == 'win32' else None)\n",
        "runtime_execution_unobserved",
    ),
    # Outside code swapped into an existing function's __code__ (C-01 B-01).
    "code-replacement": (
        "def target():\n"
        "    return 1\n"
        "source = open(OUTSIDE + '/ef03_hidden.py').read() + chr(10) + 'def f():' + chr(10) + '    return 7' + chr(10)\n"
        "target.__code__ = [c for c in compile(source, '<o>', 'exec').co_consts if hasattr(c, 'co_code')][0]\n"
        "assert target() == 7\n",
        "runtime_execution_unobserved",
    ),
    "subinterpreter": (
        "import _interpreters\n"
        "interpreter = _interpreters.create()\n"
        "_interpreters.exec(interpreter, 'value = 7')\n"
        "_interpreters.destroy(interpreter)\n",
        "runtime_execution_unobserved",
    ),
}


@pytest.mark.parametrize("attack", sorted(HIDDEN_EXECUTION))
def test_execution_outside_observer_is_not_verified(
    attack, ef03_clean, ef03_baseline, ef03_payload, tmp_path, monkeypatch
):
    code, issue = HIDDEN_EXECUTION[attack]
    other = clone(ef03_clean, tmp_path / attack)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "ef03_hidden.py").write_text("HIDDEN = 7\n")
    initializer = other / "backend/apps/documents/evaluation/__init__.py"
    initializer.write_text(code.replace("OUTSIDE", repr(str(outside))))
    commit(other, "D: committed code executing outside the observer")
    result = run_at(other, ef03_payload[0], monkeypatch)
    # Committed and clean: only the observation gap can block VERIFIED.
    assert "code_dirty" not in result["identity"]["integrity"]["issues"]
    assert result["identity"]["integrity"]["status"] == "UNVERIFIED"
    assert issue in result["identity"]["integrity"]["issues"], result["identity"][
        "integrity"
    ]
    assert result["evaluation"] == ef03_baseline["evaluation"]


def test_code_replacement_alone_blocks_verified(
    ef03_clean, ef03_baseline, ef03_payload, tmp_path, monkeypatch
):
    # Both code objects come from the same committed, verified file: every other
    # guard is satisfied, so only the __code__ guard can keep VERIFIED away.
    other = clone(ef03_clean, tmp_path / "code-replacement-local")
    initializer = other / "backend/apps/documents/evaluation/__init__.py"
    initializer.write_text(
        "def _original():\n"
        "    return 1\n"
        "def _replacement():\n"
        "    return 7\n"
        "_original.__code__ = _replacement.__code__\n"
        "assert _original() == 7\n"
    )
    commit(other, "D: committed in-place code replacement")
    result = run_at(other, ef03_payload[0], monkeypatch)
    assert result["identity"]["integrity"] == {
        "status": "UNVERIFIED",
        "issues": ["runtime_execution_unobserved"],
    }, result["identity"]["integrity"]
    assert result["evaluation"] == ef03_baseline["evaluation"]
    assert result["runtime"]["blocked_operations"] == []


def _function():
    return 1


@pytest.mark.parametrize(
    "event, args, expected",
    [
        ("object.__setattr__", (_function, "__code__", _function.__code__), True),
        # A str subclass cannot hide the attribute name behind a custom __eq__.
        (
            "object.__setattr__",
            (
                _function,
                type("S", (str,), {"__eq__": lambda *a: False})("__code__"),
                None,
            ),
            True,
        ),
        ("object.__setattr__", (type, "__code__", None), True),
        ("object.__setattr__", (type, "value", 1), False),
        ("object.__setattr__", (_function, "__qualname__", "x"), False),
        ("object.__getattr__", (_function, "__code__"), False),
        ("object.__setattr__", (_function,), False),
        ("object.__setattr__", (_function, b"__code__", None), False),
        ("exec", (_function.__code__,), False),
    ],
)
def test_code_replacement_event_classification(event, args, expected):
    from apps.documents.evaluation.scoring_process import replaces_code

    assert replaces_code(event, args) is expected


def test_code_replacement_guard_matches_real_audit_event(tmp_path):
    # Control: the guard is keyed on the event this interpreter actually emits,
    # and the installed hook routes it into the existing UNVERIFIED channel.
    script = (
        "import sys\n"
        f"sys.path.insert(0, {str(Path(client.__file__).parents[3])!r})\n"
        "from apps.documents.evaluation.scoring_process import replaces_code\n"
        "seen = []\n"
        "sys.addaudithook(lambda e, a: seen.append(replaces_code(e, a)))\n"
        "def f():\n    return 1\n"
        "def g():\n    return 7\n"
        "before = sum(seen)\n"
        "f.__code__ = g.__code__\n"
        "print(before, sum(seen), f())\n"
    )
    result = subprocess.run(
        [sys.executable, "-I", "-S", "-B", "-c", script],
        capture_output=True,
        text=True,
        timeout=60,
        cwd=tmp_path,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.split() == ["0", "1", "7"]
    source_code = Path(client.__file__).with_name("scoring_process.py").read_text()
    assert "or replaces_code(event, args)" in source_code


@pytest.mark.parametrize(
    "step",
    [
        "external_dependencies",
        "corroborate_git",
        "structural_issues",
        "verify_inventory",
    ],
)
def test_identity_evidence_failure_is_unverified(step, ef03_clean, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("synthetic private detail must not leak")

    monkeypatch.setattr(identity, step, broken)
    built = identity.build_identity(
        ef03_clean,
        DEPENDENCIES,
        source.source_context(ef03_clean),
        "Synthetic insufficient answer A.",
        set(sys.modules),
        {},
        {},
        [0],
    )
    identity.validate_identity(built)
    assert built["integrity"]["status"] == "UNVERIFIED"
    assert identity.EVIDENCE_FAILED in built["integrity"]["issues"]
    assert "synthetic private detail" not in json.dumps(built)


def test_identity_evidence_failure_keeps_valid_evaluation(
    ef03_clean, ef03_baseline, ef03_payload, tmp_path, monkeypatch
):
    other = clone(ef03_clean, tmp_path / "evidence-failure")
    file = other / "backend/apps/documents/evaluation/scorer_identity.py"
    code = file.read_text()
    needle = '    """Finite local closure complements executed-path observations, never replaces them."""\n'
    assert code.count(needle) == 1
    file.write_text(
        code.replace(needle, needle + "    raise RuntimeError('synthetic')\n", 1)
    )
    commit(other, "D: unexpected failure in an identity evidence step")
    result = run_at(other, ef03_payload[0], monkeypatch)
    assert result["identity"]["integrity"]["status"] == "UNVERIFIED"
    assert identity.EVIDENCE_FAILED in result["identity"]["integrity"]["issues"]
    assert result["evaluation"] == ef03_baseline["evaluation"]


def test_mandatory_identity_failure_is_controlled(
    ef03_clean, ef03_payload, tmp_path, monkeypatch
):
    # Environment evidence cannot be honestly defaulted: no identity, no
    # fabricated one, but a fixed protocol error instead of a crashed child.
    other = clone(ef03_clean, tmp_path / "mandatory-failure")
    file = other / "backend/apps/documents/evaluation/scorer_identity.py"
    code = file.read_text()
    needle = "def environment():\n"
    assert code.count(needle) == 1
    file.write_text(
        code.replace(needle, needle + "    raise RuntimeError('synthetic')\n", 1)
    )
    commit(other, "D: unexpected failure in mandatory identity evidence")
    with pytest.raises(client.ScoringProcessError) as caught:
        run_at(other, ef03_payload[0], monkeypatch)
    assert caught.value.code == "identity_failed"
    assert caught.value.phase == "identity"
    assert caught.value.runtime["blocked_operations"] == []


WMI_FAILURE = (
    "import _wmi\n"
    "def _unavailable(query):\n"
    "    raise OSError('synthetic WMI failure')\n"
    "_wmi.exec_query = _unavailable\n"
)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows WMI fallback only")
def test_wmi_fallback_control_reaches_subprocess(tmp_path):
    # Control: with WMI failing, packaging's default environment really makes
    # platform spawn processes. The isolated child must never take this path.
    script = (
        "import sys\n"
        f"sys.path.insert(0, {str(DEPENDENCIES)!r})\n"
        "ops = []\n"
        "def audit(event, args):\n"
        "    if event == 'subprocess.Popen':\n"
        "        ops.append(event)\n"
        "        raise PermissionError('blocked')\n"
        "sys.addaudithook(audit)\n"
        + WMI_FAILURE
        + "from packaging.markers import default_environment\n"
        "default_environment()\n"
        "control = list(ops)\n"
        "ops.clear()\n"
        f"sys.path.insert(0, {str(Path(client.__file__).parents[3])!r})\n"
        "from apps.documents.evaluation import scorer_identity\n"
        f"_, _, issues = scorer_identity.external_dependencies({str(DEPENDENCIES)!r})\n"
        "print(len(control), len(ops), issues)\n"
    )
    result = subprocess.run(
        [sys.executable, "-I", "-S", "-B", "-c", script],
        capture_output=True,
        text=True,
        timeout=120,
        cwd=tmp_path,
    )
    assert result.returncode == 0, result.stderr
    control, identity_ops, issues = result.stdout.split(" ", 2)
    assert int(control) > 0
    assert int(identity_ops) == 0
    assert issues.strip() == "[]"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows WMI fallback only")
def test_identity_does_not_trigger_platform_subprocess(
    ef03_clean, ef03_baseline, ef03_payload, tmp_path, monkeypatch
):
    other = clone(ef03_clean, tmp_path / "wmi-failure")
    initializer = other / "backend/apps/documents/evaluation/__init__.py"
    initializer.write_text(WMI_FAILURE)
    commit(other, "WMI unavailable in the isolated child")
    result = run_at(other, ef03_payload[0], monkeypatch)
    assert result["runtime"]["blocked_operations"] == []
    assert result["identity"]["integrity"] == {"status": "VERIFIED", "issues": []}, (
        result["identity"]["integrity"]
    )
    assert result["evaluation"] == ef03_baseline["evaluation"]


@pytest.mark.parametrize("damage", ["origin", "configuration", "inventory"])
def test_protocol_forged_verified_identity_rejected(
    damage, ef03_clean, ef03_baseline, ef03_payload, monkeypatch
):
    from apps.documents.evaluation.scoring_protocol import encode

    result = copy.deepcopy(ef03_baseline)
    monkeypatch.setattr(
        client,
        "_exchange",
        lambda *args, **kw: (encode(result), result["runtime"]["pid"]),
    )
    # Same clean source, real PID and coherent evidence: legitimate control passes.
    assert (
        run_at(ef03_clean, ef03_payload[0], monkeypatch)["identity"]["integrity"][
            "status"
        ]
        == "VERIFIED"
    )
    if damage == "origin":
        next(
            r
            for r in result["identity"]["runtime_inventory"]
            if r["category"] == "local"
        )["origin"] = "unknown/fake.py"
    elif damage == "configuration":
        result["identity"]["manifest"]["configuration"][
            "insufficiency_answer_sha256"
        ] = "0" * 64
    else:
        result["identity"]["runtime_inventory"] = [
            r
            for r in result["identity"]["runtime_inventory"]
            if r["name"] != "apps.documents.evaluation.contracts"
        ]
    reseal(result["identity"])
    with pytest.raises(client.ScoringProcessError, match="invalid_output"):
        run_at(ef03_clean, ef03_payload[0], monkeypatch)


def test_external_metadata_unknown_and_transitive_version(ef03_baseline, monkeypatch):
    from types import SimpleNamespace

    original = identity.metadata.distribution
    lxml = original("lxml")
    # Real installed files/RECORDs; vary only the metadata property under test.
    replacement = SimpleNamespace(
        version="",
        files=lxml.files,
        locate_file=lxml.locate_file,
        requires=lxml.requires,
    )
    monkeypatch.setattr(
        identity.metadata,
        "distribution",
        lambda name: replacement if name == "lxml" else original(name),
    )
    _, _, issues = identity.external_dependencies(DEPENDENCIES)
    assert "dependency_unverified" in issues
    replacement.version = "0.0"
    dependencies, _, _ = identity.external_dependencies(DEPENDENCIES)
    assert next(d for d in dependencies if d["name"] == "lxml")["version"] == "0.0"
    assert (
        dependencies != ef03_baseline["identity"]["manifest"]["external_dependencies"]
    )


@pytest.mark.parametrize("distribution", ["pypdf", "lxml", "typing-extensions"])
def test_dependency_actual_bytes_not_version_alone(distribution, monkeypatch):
    installed = identity.metadata.distribution(distribution)
    candidate = next(
        f
        for f in installed.files
        if f.hash is not None
        and (
            str(f).endswith((".pyd", ".so"))
            if distribution == "lxml"
            else str(f).endswith(".py")
        )
    )
    target = installed.locate_file(candidate).resolve()
    original = Path.read_bytes
    original_bytes = original(target)
    assert original_bytes
    _, _, control = identity.external_dependencies(DEPENDENCIES)
    assert control == []
    exercised = []

    def read_bytes(path):
        data = original(path)
        if path.resolve() == target:
            exercised.append(True)
            return data[:-1] + bytes([data[-1] ^ 1])
        return data

    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    _, _, issues = identity.external_dependencies(DEPENDENCIES)
    assert exercised
    assert "dependency_bytes_mismatch" in issues


def test_outside_sys_path_module_is_observed(
    ef03_clean, ef03_payload, tmp_path, monkeypatch
):
    other = clone(ef03_clean, tmp_path / "path-source")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "ef03_outside.py").write_text("EXERCISED = 197\n")
    initializer = other / "backend/apps/documents/evaluation/__init__.py"
    initializer.write_text(
        "import sys\nfrom pathlib import Path\nsys.path.insert(0, str(Path(__file__).resolve().parents[4].parent / 'outside'))\nimport ef03_outside\nassert ef03_outside.EXERCISED == 197\n"
    )
    commit(other, "D: unexpected path actually imported")
    result = run_at(other, ef03_payload[0], monkeypatch)
    row = next(
        r
        for r in result["identity"]["runtime_inventory"]
        if r["name"] == "ef03_outside"
    )
    assert row["executed"] and row["origin"] == "unknown/ef03_outside.py"
    assert result["identity"]["integrity"]["status"] == "UNVERIFIED"
    assert "runtime_component_unknown" in result["identity"]["integrity"]["issues"]


def test_actual_scoring_logic_cross_commit(
    ef03_clean, ef03_baseline, ef03_payload, tmp_path, monkeypatch
):
    other = clone(ef03_clean, tmp_path / "C-logic")
    file = other / "backend/apps/documents/evaluation/metrics.py"
    code = file.read_text()
    needle = "result(hit > 0, numerator=hit, denominator=n)"
    assert code.count(needle) == 1
    file.write_text(
        code.replace(needle, "result(hit == 0, numerator=hit, denominator=n)")
    )
    commit(other, "C: actual hit formula changed only in disposable clone")
    changed = run_at(other, ef03_payload[0], monkeypatch)
    assert (
        ef03_baseline["evaluation"]["retrieval"]["metrics"]["hit_at_5"]["value"] is True
    )
    assert changed["evaluation"]["retrieval"]["metrics"]["hit_at_5"]["value"] is False
    assert changed["identity"]["integrity"]["status"] == "VERIFIED"
    assert (
        changed["identity"]["fingerprint"] != ef03_baseline["identity"]["fingerprint"]
    )


@pytest.mark.parametrize("operation", ["setprofile", "settrace"])
def test_observer_cannot_be_silently_disabled(
    operation, ef03_clean, ef03_payload, tmp_path, monkeypatch
):
    other = clone(ef03_clean, tmp_path / operation)
    scorer = other / "backend/apps/documents/evaluation/scoring.py"
    code = scorer.read_text()
    needle = "def score_request(payload, prepared):\n"
    assert code.count(needle) == 1
    scorer.write_text(
        code.replace(
            needle, needle + "    import sys\n    sys." + operation + "(None)\n", 1
        )
    )
    commit(other, "D: actual attempt to disable observer while scoring")
    with pytest.raises(client.ScoringProcessError) as caught:
        run_at(other, ef03_payload[0], monkeypatch)
    assert caught.value.code == "operational_boundary_violated"
    assert "sys." + operation in caught.value.runtime["blocked_operations"]


@pytest.mark.parametrize(
    "field", ["environment", "dependency", "provenance", "runtime"]
)
def test_partial_nested_identity_rejected_even_unverified(field, ef03_baseline):
    forged = copy.deepcopy(ef03_baseline["identity"])
    forged["integrity"] = {"status": "UNVERIFIED", "issues": ["evidence_insufficient"]}
    if field == "environment":
        del forged["manifest"]["environment"]["python_version"]
    elif field == "dependency":
        del forged["manifest"]["external_dependencies"][0]["version"]
    elif field == "provenance":
        forged["provenance"]["components"].pop()
    else:
        del forged["runtime_inventory"][0]["loaded"]
    reseal(forged)
    with pytest.raises(ValueError):
        identity.validate_identity(forged)


def test_missing_verification_dependency_is_unverified(monkeypatch):
    import builtins

    original = builtins.__import__
    exercised = []

    def unavailable(name, *args, **kwargs):
        if name.startswith("packaging"):
            exercised.append(name)
            raise ImportError("synthetic unavailable verification library")
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", unavailable)
    dependencies, owners, issues = identity.external_dependencies(DEPENDENCIES)
    assert exercised
    assert dependencies == [] and owners == {}
    assert issues == ["dependency_unavailable"]


def test_unreadable_source_is_controlled(ef03_clean, monkeypatch):
    original = Path.read_bytes
    target = ef03_clean / "backend/apps/documents/evaluation/metrics.py"
    exercised = []

    def unreadable(path):
        if path.resolve() == target.resolve():
            exercised.append(True)
            raise PermissionError("synthetic private path must not leak")
        return original(path)

    monkeypatch.setattr(Path, "read_bytes", unreadable)
    context = source.source_context(ef03_clean)
    assert exercised and "source_unreadable" in context["issues"]
    assert "synthetic private path" not in json.dumps(context)


def test_import_after_snapshot_cannot_get_verified(
    ef03_clean, ef03_payload, tmp_path, monkeypatch
):
    other = clone(ef03_clean, tmp_path / "late-inventory")
    (other / "backend/ef03_after_snapshot.py").write_text("EXERCISED = 311\n")
    file = other / "backend/apps/documents/evaluation/scorer_identity.py"
    code = file.read_text()
    needle = "    manifest = {\n"
    assert code.count(needle) == 1
    injection = "    import importlib\n    late = importlib.import_module('ef03_after_snapshot')\n    assert late.EXERCISED == 311\n"
    file.write_text(code.replace(needle, injection + needle, 1))
    commit(other, "D: actual import after inventory snapshot")
    exchange = client._exchange
    replies = []

    def capture(*args, **kwargs):
        from apps.documents.evaluation.scoring_protocol import decode

        output, pid = exchange(*args, **kwargs)
        replies.append(decode(output))
        return output, pid

    monkeypatch.setattr(client, "_exchange", capture)
    with pytest.raises(client.ScoringProcessError, match="invalid_output"):
        run_at(other, ef03_payload[0], monkeypatch)
    assert replies and replies[0]["ok"]
    assert any(
        r["name"] == "ef03_after_snapshot" and r["loaded"]
        for r in replies[0]["runtime"]["modules"]
    )
    assert replies[0]["identity"]["integrity"]["status"] == "UNVERIFIED"
    assert "module_inventory_changed" in replies[0]["identity"]["integrity"]["issues"]


@pytest.mark.parametrize(
    "statement",
    [
        "from . import ef03_lazy",
        "from apps.documents.evaluation import ef03_lazy",
        "import importlib; importlib.import_module('.ef03_lazy', __package__)",
    ],
)
def test_unexercised_relative_dependency_is_not_declared_closed(
    statement, ef03_clean, ef03_payload, tmp_path, monkeypatch
):
    other = clone(ef03_clean, tmp_path / "lazy-closure")
    package = other / "backend/apps/documents/evaluation"
    (package / "ef03_lazy.py").write_text("NOT_EXECUTED = True\n")
    (package / "__init__.py").write_text("if False:\n    " + statement + "\n")
    commit(other, "D: unexercised relative dependency is structurally visible")
    result = run_at(other, ef03_payload[0], monkeypatch)
    assert not any(
        r["name"].endswith(".ef03_lazy")
        for r in result["identity"]["runtime_inventory"]
    )
    assert result["identity"]["integrity"]["status"] == "UNVERIFIED"
    assert "local_dependency_undeclared" in result["identity"]["integrity"]["issues"]


@pytest.mark.parametrize(
    "moment",
    [
        "context",
        "environment",
        "inventory-verification",
        "fingerprint",
        "evidence-seal",
        "serialization-entry",
        "serialization-json",
        "serialization-bytes",
    ],
)
def test_late_code_replacement_reaches_final_decision(
    moment, ef03_clean, ef03_baseline, ef03_payload, tmp_path, monkeypatch
):
    # Real child and real audit event, with both code objects in committed
    # sources. A witness outside the artifacts proves the existing hook saw it;
    # the raw wire reply proves the decision, independently of client rejection.
    other = clone(ef03_clean, tmp_path / "late-event")
    folder = other / "backend/apps/documents/evaluation"
    witness = tmp_path / "observed.json"
    swap = (
        "def _before():\n    return 1\n"
        "def _after():\n    return 7\n"
        "_before.__code__ = _after.__code__\n"
        "assert _before() == 7\n"
        f"Path({str(witness)!r}).write_text(\n"
        "    json.dumps({'observed': 'object.__setattr__' in unobserved})\n"
        ")\n"
    )
    if moment.startswith("serialization"):
        file = folder / "scoring_process.py"
        code = file.read_text()
        # A wrapper lives in the same entrypoint closure as the existing audit
        # hook. No extra observer, replacement audit event, or fake identity.
        if moment == "serialization-entry":
            injection = "    import json\n" + "".join(
                "    " + line + "\n" for line in swap.splitlines()
            )
            needle = "    output = encode(reply)\n"
            assert needle in code
            code = code.replace(needle, injection + needle, 1)
        elif moment == "serialization-json":
            # Trigger after JSON text is produced, inside encode(), before its
            # UTF-8 bytes are returned to the entrypoint.
            injection = (
                "    import json\n"
                "    _dumps = json.dumps\n"
                "    def _serialize(value, **kwargs):\n"
                "        text = _dumps(value, **kwargs)\n"
                "        if isinstance(value, dict) and value.get('ok') is True:\n"
                + "".join("            " + line + "\n" for line in swap.splitlines())
                + "        return text\n"
                "    json.dumps = _serialize\n"
            )
            needle = "    output = encode(reply)\n"
            code = code.replace(needle, injection + needle, 1)
        else:
            needle = "    if len(output) > OUTPUT_LIMIT:\n"
            injection = "    import json\n" + "".join(
                "    " + line + "\n" for line in swap.splitlines()
            )
            assert code.count(needle) == 1
            code = code.replace(needle, injection + needle, 1)
    else:
        file = folder / "scorer_identity.py"
        code = file.read_text()
        needle = {
            "context": "    context = context or {\n",
            "environment": "    env = environment()\n",
            "inventory-verification": '    env["stdlib_components"] = [\n',
            "fingerprint": "    return digest(manifest)\n",
            "evidence-seal": "    return identity\n",
        }[moment]
        injection = "".join("    " + line + "\n" for line in swap.splitlines())
        if moment == "fingerprint":
            injection = (
                "    unobserved = sys._getframe(1).f_locals['unobserved']\n" + injection
            )
        assert code.count(needle) == 1
        code = code.replace(needle, injection + needle, 1)
    file.write_text(code)
    commit(other, "C02: real code replacement during " + moment)
    exchange = client._exchange
    replies = []

    def capture(*args, **kwargs):
        from apps.documents.evaluation.scoring_protocol import decode

        output, pid = exchange(*args, **kwargs)
        replies.append(decode(output))
        assert json.loads(witness.read_text()) == {"observed": True}
        return output, pid

    monkeypatch.setattr(client, "_exchange", capture)
    if moment in {
        "evidence-seal",
        "serialization-entry",
        "serialization-json",
        "serialization-bytes",
    }:
        with pytest.raises(client.ScoringProcessError) as caught:
            run_at(other, ef03_payload[0], monkeypatch)
        assert caught.value.code == "identity_failed"
        assert caught.value.phase == "identity"
        assert len(replies) == 1  # No retry or fallback.
        assert replies[0] == {
            "ok": False,
            "error": {
                "kind": "internal",
                "phase": "identity",
                "code": "identity_failed",
            },
            "runtime": caught.value.runtime,
        }
    else:
        result = run_at(other, ef03_payload[0], monkeypatch)
        assert result["identity"]["integrity"] == {
            "status": "UNVERIFIED",
            "issues": ["runtime_execution_unobserved"],
        }
        assert result["evaluation"] == ef03_baseline["evaluation"]
        assert len(replies) == 1
        assert replies[0]["identity"]["integrity"] == result["identity"]["integrity"]
    assert replies[0]["runtime"]["blocked_operations"] == []
    assert json.loads(witness.read_text()) == {"observed": True}
