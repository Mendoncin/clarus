"""D-14 R5 scope: explicit F07 identity and one-to-one C01 replacement."""

import hashlib
import json
import os
import runpy
import site
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from .systemic_c01 import ADAPTED, ORIGINAL
from .systemic_support import preflight, require

BASE = "clarus_f07_bk023"
TEST = "test_" + BASE
ROOT = Path(__file__).resolve().parents[2]
GATE = ROOT / "docs/bk-023-evidence/p4-d14/b1-gate.json"
WORKERS = {"f07_remediation_worker.py", "f07_rv1_worker.py"}


def validate_scope(m, env):
    require(m.get("profile") == "r5-f07", "R5 explicit resource profile")
    require(env.get("BK023_PROFILE") == "R5", "F07 identity reserved for R5")
    gate = json.loads(GATE.read_text(encoding="utf-8"))
    require(gate["status"] == "passed", "R5 B1 gate not passed")
    require(
        hashlib.sha256(GATE.read_bytes()).hexdigest() == m.get("b1_gate_sha256"),
        "R5 B1 gate identity",
    )
    for name, digest in gate["source_sha256"].items():
        require(
            hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == digest,
            "R5 B1 validated source changed",
        )
    real_path = GATE.parent / gate.get(
        "real_validation_summary", "b1-real-resource/summary.json"
    )
    if "real_summary_sha256" in gate:
        require(
            hashlib.sha256(real_path.read_bytes()).hexdigest()
            == gate["real_summary_sha256"],
            "R5 B1 real proof digest",
        )
    real = json.loads(real_path.read_text())
    require(
        real["exit_code"] == 0 and real["counts"]["passed"] == 3, "R5 real B1 proof"
    )
    require(
        m["pg_id"] != real["services"][0]["container_id"],
        "R5 requires new cluster after B1",
    )
    require(m.get("database") == BASE, "R5 exact manifest database")
    return BASE


def validate_database(m):
    import psycopg

    validate_scope(m, os.environ)
    name = os.environ["DB_NAME"]
    require(name in {BASE, TEST}, "R5 exact selected database")
    with psycopg.connect(
        host="127.0.0.1",
        port=m["pg_port"],
        dbname=name,
        user="bk023",
        password=m["run"],
        connect_timeout=5,
    ) as connection:
        row = connection.execute(
            "SELECT current_database(), current_user, system_identifier::text FROM pg_control_system()"
        ).fetchone()
        require(
            row == (name, "bk023", m["pg_system_id"]),
            "R5 database/role/cluster identity",
        )
        require(
            connection.execute(
                "SELECT rolsuper OR rolcreatedb FROM pg_roles WHERE rolname=current_user"
            ).fetchone()
            == (True,),
            "R5 required own-role privileges",
        )


def worker_command(command, env, m):
    require(type(command) is list and len(command) == 3, "R5 worker command structure")
    require(
        Path(command[0]).resolve()
        in {Path(sys.executable).resolve(), Path(sys._base_executable).resolve()},
        "R5 worker interpreter",
    )
    target, config = Path(command[1]).resolve(), Path(command[2]).resolve()
    require(
        target.name in WORKERS and target.parent == Path(__file__).resolve().parent,
        "R5 historical worker allowlist",
    )
    require(
        config.is_file() and config.is_relative_to(Path(m["root"]).resolve()),
        "R5 owned worker config",
    )
    for key, value in (
        ("DB_HOST", "127.0.0.1"),
        ("DB_PORT", str(m["pg_port"])),
        ("DB_NAME", TEST),
        ("DB_USER", "bk023"),
        ("DB_PASSWORD", m["run"]),
        ("BK023_MANIFEST", os.environ["BK023_MANIFEST"]),
        ("BK023_PROFILE", "R5"),
    ):
        require(env.get(key) == value, "R5 worker configuration: " + key)
    return [
        sys._base_executable,
        "-m",
        "tests.systemic_f07_bootstrap",
        str(target),
        str(config),
    ]


class R5Boundary:
    """Collection replacement and local F07 module facades, R5 only."""

    def __init__(self, full_selection, evidence_directory=None):
        self.full_selection = full_selection
        self.evidence_directory = evidence_directory
        self.mapping = {
            "original": ORIGINAL,
            "adapted": ADAPTED,
            "property": "real pg_dump/restore with continuity of external authority",
            "original_collected": False,
            "original_deselected": False,
            "adapted_selected": False,
        }

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_collection_modifyitems(self, config, items):
        original = [item for item in items if item.nodeid == ORIGINAL]
        adapted = [item for item in items if item.nodeid == ADAPTED]
        require(len(adapted) == 1, "R5 adapter collected exactly once")
        if self.full_selection:
            require(len(original) == 1, "R5 original C01 inventory")
        self.mapping["original_collected"] = bool(original)
        if original:
            items.remove(original[0])
            config.hook.pytest_deselected(items=original)
            self.mapping["original_deselected"] = True
        # Admit only the explicitly mapped adapter into the default selection.
        # It remains opt-in integration outside this R5 collection boundary.
        require(
            sum(item.path == adapted[0].path for item in items) == 1,
            "R5 adapter module has unexpected additional cases",
        )
        for node in adapted[0].listchain():
            if getattr(node, "path", None) == adapted[0].path:
                node.own_markers[:] = [
                    m for m in node.own_markers if m.name != "integration"
                ]
        yield
        require(
            not any(item.nodeid == ORIGINAL for item in items),
            "R5 unsafe original C01 selected",
        )
        require(
            sum(item.nodeid == ADAPTED for item in items) == 1,
            "R5 adapter absent/duplicated",
        )
        self.mapping["adapted_selected"] = True

    def pytest_runtest_logreport(self, report):
        if report.nodeid == ADAPTED and report.when == "call":
            self.mapping["adapted_result"] = report.outcome

    def pytest_sessionfinish(self):
        if self.evidence_directory:
            (Path(self.evidence_directory) / "r5-boundary.json").write_text(
                json.dumps(self.mapping, indent=2), encoding="utf-8"
            )

    @pytest.fixture(autouse=True)
    def owned_f07_worker_boundary(self, request, monkeypatch):
        if request.node.path.name not in {"test_f07_remediation.py", "test_f07_rv1.py"}:
            yield
            return
        from .systemic_guards import WORKERS as LIVE
        from .systemic_support import record_owned_worker

        m = preflight()
        validate_scope(m, os.environ)
        owned = []

        def launch(command, **kwargs):
            preflight()
            checked = worker_command(command, kwargs.get("env", {}), m)
            # Launch the real interpreter, so historical .kill() reaps the
            # worker itself rather than only a Windows venv launcher.
            kwargs["env"] = dict(
                kwargs["env"],
                PYTHONPATH=os.pathsep.join(
                    [str(ROOT / "backend"), *site.getsitepackages()]
                ),
            )
            child = subprocess.Popen(checked, **kwargs)
            owned.append(child)
            LIVE.add(child)
            record_owned_worker(child, "tests.systemic_f07_bootstrap")
            return child

        def kill_owned(command, **kwargs):
            require(
                type(command) is list
                and len(command) == 5
                and command[0] == "taskkill.exe"
                and command[1] == "/PID"
                and command[3:] == ["/T", "/F"],
                "R5 historical taskkill shape",
            )
            require(
                any(p.pid == int(command[2]) and p.poll() is None for p in owned),
                "R5 taskkill own live child",
            )
            return subprocess.run(command, **kwargs)

        facade = SimpleNamespace(Popen=launch, PIPE=subprocess.PIPE, run=kill_owned)
        monkeypatch.setattr(request.module, "subprocess", facade)
        try:
            yield
        finally:
            for child in owned:
                if child.poll() is None:
                    child.kill()
                child.wait(timeout=15)
                LIVE.discard(child)
            preflight()


def worker_main():
    from .systemic_provider import install
    from .systemic_support import manifest

    m = manifest()
    validate_scope(m, os.environ)
    target = Path(sys.argv[1]).resolve()
    require(
        target.name in WORKERS and target.parent == Path(__file__).resolve().parent,
        "F07 bootstrap target",
    )
    require(os.environ.get("DB_NAME") == TEST, "F07 worker exact test identity")
    install(m)
    preflight()  # before Django or the historical worker can touch a database
    sys.argv = [str(target), *sys.argv[2:]]
    runpy.run_path(str(target), run_name="__main__")


def cleanup_test_databases(m):
    """External cleanup after executor exit; only fresh R5's exact names.

    The caller must first prove that no owned worker is alive. Unknown names
    are reported rather than dropped. The base/control databases are retained.
    """
    import psycopg
    from psycopg import sql

    from .systemic_profiles import cleanup_state

    preflight()
    validate_scope(m, os.environ)
    cleanup_state(m, allow_owned_r5_databases=True)
    intent = json.loads((Path(m["root"]) / "r5-execution-intent.json").read_text())
    require(
        intent["run"] == m["run"]
        and intent["pg_system_id"] == m["pg_system_id"]
        and intent["databases_initially_absent"] == [TEST, TEST + "_restore"],
        "R5 external cleanup intent",
    )
    removed = []
    with psycopg.connect(
        host="127.0.0.1",
        port=m["pg_port"],
        dbname=BASE,
        user="bk023",
        password=m["run"],
        autocommit=True,
    ) as c:
        require(
            c.execute(
                "SELECT system_identifier::text FROM pg_control_system()"
            ).fetchone()
            == (m["pg_system_id"],),
            "R5 cleanup cluster identity",
        )
        rows = c.execute(
            "SELECT datname, pg_get_userbyid(datdba) FROM pg_database WHERE datname LIKE 'test_%'"
        ).fetchall()
        require(
            all(
                name in {TEST, TEST + "_restore"} and owner == "bk023"
                for name, owner in rows
            ),
            "R5 unknown database residue",
        )
        for name, _ in rows:
            preflight()
            c.execute(
                sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name))
            )
            removed.append(name)
    return {"removed_exact_owned_databases": removed, "base_preserved": BASE}


def prepare_global_execution(ev, m):
    """B3 inspection after collection, before the single full pytest process."""
    from .systemic_evidence import sha

    preflight()
    validate_scope(m, os.environ)
    collection = ev.data["processes"][-1]
    require(
        ORIGINAL not in collection["selected"]
        and collection["deselected"].count(ORIGINAL) == 1,
        "R5 original explicitly deselected once",
    )
    require(collection["selected"].count(ADAPTED) == 1, "R5 replacement exactly once")
    final_r1 = GATE.parent / "r1-final-candidate/summary.json"
    r1 = json.loads(final_r1.read_text())
    require(r1["exit_code"] == 0, "B3 requires green current R1 safety controls")
    require(
        (GATE.parent / "r1-final-candidate/source-sha256.json").read_bytes()
        == (ev.directory / "source-sha256.json").read_bytes(),
        "B3 R1 candidate identity differs",
    )
    b2 = json.loads((GATE.parent / "b2-gate.json").read_text())
    require(b2["status"] == "passed", "B3 F07/C01 focal gate")
    input_identity = verify_global_inputs()
    ev.data["global_input_identity"] = input_identity
    audit = audit_historical_targets(collection["selected"])
    require(not audit["unreviewed_modules"], "B3 newly discovered external dependency")
    (ev.directory / "historical-target-audit.json").write_text(
        json.dumps(audit, indent=2), encoding="utf-8"
    )
    import psycopg

    with psycopg.connect(
        host="127.0.0.1",
        port=m["pg_port"],
        dbname=BASE,
        user="bk023",
        password=m["run"],
    ) as c:
        require(
            not c.execute(
                "SELECT datname FROM pg_database WHERE datname IN (%s,%s)",
                (TEST, TEST + "_restore"),
            ).fetchall(),
            "B3 test/restore database preexists",
        )
    intent = {
        "run": m["run"],
        "pg_system_id": m["pg_system_id"],
        "databases_initially_absent": [TEST, TEST + "_restore"],
    }
    (Path(m["root"]) / "r5-execution-intent.json").write_text(json.dumps(intent))
    gate = {
        "gate": "B3",
        "status": "passed",
        "selection": "historical not integration plus explicit C01 adapter admission",
        "collected_before_deselection": collection[
            "total_collected_before_deselection"
        ],
        "selected": len(collection["selected"]),
        "deselected": len(collection["deselected"]),
        "mapping": {"original": ORIGINAL, "adapted": ADAPTED},
        "execution_limit_seconds": 10800,
        "external_watchdog": "owned Popen tree; deadline tested in R1",
        "external_cleanup": "worker inventory before exact owned DB cleanup; own media guarded",
        "global_input_identity": input_identity,
        "r1_summary_sha256": sha(final_r1),
        "historical_target_audit_sha256": sha(
            ev.directory / "historical-target-audit.json"
        ),
    }
    (ev.directory / "b3-gate.json").write_text(
        json.dumps(gate, indent=2), encoding="utf-8"
    )
    return gate


def audit_historical_targets(selected):
    import ast
    import re

    from .systemic_evidence import sha

    reviewed = {
        "test_f07_remediation.py": "original C01 excluded; mapped boundary; F07 process facades and own PID taskkill",
        "test_f07_rv1.py": "F07 guarded process bootstrap, exact own endpoint; historical process barriers",
        "test_jobs.py": "isolated configuration subprocesses, memory broker",
        "test_observability_foundation.py": "configuration subprocess; real worker integration deselected",
        "test_observability_x01.py": "real worker integration deselected",
        "test_security_cache_integration.py": "real cache integration deselected",
        "test_security_admin.py": "configuration subprocesses, no external database lifecycle",
        "test_f05_rr1cf_evidence.py": "own temporary checkpoint validation subprocess",
    }
    rows, unreviewed = [], []
    for relative in sorted({node.split("::", 1)[0] for node in selected}):
        path = ROOT / relative
        tree = ast.parse(path.read_text(encoding="utf-8"))
        external = []
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name)
                and (
                    (
                        node.func.value.id == "subprocess"
                        and node.func.attr
                        in {"Popen", "run", "call", "check_call", "check_output"}
                    )
                    or (
                        node.func.value.id == "os"
                        and node.func.attr in {"system", "execv"}
                    )
                )
            ):
                external.append(
                    {
                        "line": node.lineno,
                        "call": node.func.value.id + "." + node.func.attr,
                    }
                )
        fixed = [
            {"line": i, "risk": "fixed historical target / database DDL"}
            for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
            if re.search(r"clarus-bk012|55432|CREATE DATABASE|DROP DATABASE", line)
        ]
        if not external and not fixed:
            continue
        classification = reviewed.get(path.name)
        if path.name.startswith("test_evaluation_phase_"):
            classification = "historical offline oracle/archival/configuration subprocesses; own temporary copies; no Docker target or shared service"
        if path.name.startswith("test_systemic_"):
            classification = "explicit harness controls in temporary copies or negative mocks; B1 real-resource cases remain integration-deselected"
        if classification is None:
            unreviewed.append(relative)
        rows.append(
            {
                "module": relative,
                "source_sha256": sha(path),
                "external_calls": external,
                "fixed_references": fixed,
                "treatment": classification,
            }
        )
    return {
        "scope": "selected modules plus manually inspected auxiliary workers/launchers",
        "modules": rows,
        "unreviewed_modules": unreviewed,
        "unselected_dangerous_launchers": [
            "f06_verify.py",
            "f07_verify.py",
            "f06_browsers.py",
        ],
        "unselected_launcher_reachability": "repository search found no selected test importing or invoking them",
        "manual_survey": "Only original C01 performs fixed-container database dump/restore; mapped 1:1. F07 children retain historical bodies behind scoped bootstrap. No newly discovered destructive shared dependency.",
    }


def verify_global_inputs(root=ROOT):
    """Validate the fixed corpus prerequisite before admitting test bodies.

    The product's pinned digest is reused, never normalized or repinned here.
    A CRLF checkout must be exported to canonical Git bytes, not silently fixed.
    This runs once at the B3 boundary, so intentional bad-input tests can still
    exercise the unchanged product policy during the actual suite.
    """
    import unicodedata

    from apps.conversations import knowledge_gap_evaluation_text as policy

    relative = "backend/apps/conversations/evaluation_unicode/confusables-15.1-pt.json"
    data = (Path(root) / relative).read_bytes()
    observed = hashlib.sha256(data).hexdigest()
    require(
        observed == policy.MAPPING_DIGEST,
        "R5 fixed Unicode input digest; use canonical Git bytes (LF), no test bodies admitted",
    )
    require(
        unicodedata.unidata_version == policy.UNICODE_VERSION,
        "R5 Python Unicode database version",
    )
    return {
        "path": relative,
        "sha256": observed,
        "product_digest_unchanged": True,
        "python_unicode_version": unicodedata.unidata_version,
        "kind": "static candidate prerequisite; no runtime normalization",
    }
