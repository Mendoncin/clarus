"""Named R1-R5 orchestration for run_systemic; pytest/Node remain the executors."""

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

from .systemic_evidence import RunEvidence, external_junit, sanitize
from .systemic_support import require

ROOT = Path(__file__).resolve().parents[2]
TESTS = "backend/tests/"
R1 = [
    TESTS + name + ".py"
    for name in (
        "test_bk023_capture_contract",
        "test_bk024_capture_contract",
        "test_bk024_capture_v2_contract",
        "test_bk024_capture_v3_contract",
        "test_bk024_capture_v4_contract",
        "test_bk024_capture_v5_contract",
        "test_bk024_capture_v6_contract",
        "test_bk024_capture_v7_contract",
        "test_bk022_capture_contract",
        "test_systemic_preflight",
        "test_systemic_provider",
        "test_systemic_bootstrap",
        "test_systemic_linux_preflight",
        "test_systemic_profiles",
        "test_systemic_evidence",
        "test_panel_fixture_calendar",
        "test_systemic_c01_safety",
        "test_systemic_r5_safety",
    )
]
R2 = [
    TESTS + name
    for name in (
        "test_security_adversarial.py::test_AT02_AT05_provider_boundary",
        "test_security_adversarial.py::test_CD01_four_by_four_channels",
        "test_rag.py::test_real_search_scopes_before_limit",
        "test_indexing_concurrency.py",
        "test_document_processing_concurrency.py::test_claim_row_lock_serializes_attempt_allocation",
        "test_integrations.py::test_identity_scoped_before_lookup_for_reads_and_writes",
        "test_conversation_sources.py",
        "test_feedback.py",
        "test_feedback_transactions.py",
        "test_cohort_api.py",
        "test_cohort_publication.py",
        "test_f08_acceptance.py",
    )
]
R3_SYSTEMIC = [
    TESTS + name + ".py"
    for name in (
        "test_systemic_pipeline",
        "test_systemic_isolation",
        "test_systemic_integration",
        "test_systemic_broker",
        "test_systemic_provider_failures",
        "test_systemic_retry",
        "test_systemic_concurrency",
        "test_systemic_transport",
        "test_systemic_feedback_analytics",
    )
]
R3_HISTORY = [
    TESTS + "test_jobs_integration.py::test_redis_worker_execution_and_failure",
    TESTS + "test_systemic_historical_integration.py",
    TESTS + "test_systemic_regressions.py",
]
SELECTIONS = {
    "R1": R1,
    "R2": R2,
    "R3": R3_SYSTEMIC + R3_HISTORY,
    "R4": [
        "widget-browser-smoke.mjs",
        "feedback-browser-smoke.mjs",
        "panel-browser-smoke.mjs",
        TESTS + "test_systemic_browser.py",
    ],
    "R5": ["backend/tests (historical default: not integration)"],
}


def require_integrations(env):
    for key, expected in (
        ("CLARUS_INTEGRATION_BROKER_URL", "BK023_BROKER"),
        ("CLARUS_SECURITY_TEST_CACHE_URL", "BK023_CACHE"),
    ):
        require(
            env.get(key) and env[key] == env.get(expected),
            "mandatory owned integration selection: " + key,
        )


def require_chrome(env):
    executable = env.get("CLARUS_BROWSER") or (
        r"C:\Program Files\Google\Chrome\Application\chrome.exe"
        if os.name == "nt"
        else "chromium"
    )
    require(
        Path(executable).is_file() or shutil.which(executable), "Chrome unavailable"
    )
    require(shutil.which("node"), "Node unavailable")
    return executable


def service_evidence(m):
    import psycopg

    with psycopg.connect(
        host="127.0.0.1",
        port=m["pg_port"],
        dbname="bk023",
        user="bk023",
        password=m["run"],
        connect_timeout=5,
    ) as connection:
        pg = connection.execute(
            "SELECT version(), system_identifier::text FROM pg_control_system()"
        ).fetchone()
        vector = connection.execute(
            "SELECT default_version FROM pg_available_extensions WHERE name='vector'"
        ).fetchone()
    rows = [
        {
            "kind": "postgresql",
            "container_id": m["pg_id"],
            "system_identifier": pg[1],
            "version": pg[0],
            "pgvector_available": vector[0],
            "disposable_verified": True,
        }
    ]
    if m.get("profile") not in {"pg-only", "ci-pg", "r5-f07"}:
        import redis

        with redis.Redis.from_url(
            os.environ["BK023_BROKER"], socket_timeout=5
        ) as client:
            info = client.info("server")
        rows.append(
            {
                "kind": "redis",
                "container_id": m["redis_id"],
                "run_id": info["run_id"],
                "version": info["redis_version"],
                "broker_db": 0,
                "cache_db": 1,
                "sentinel_db": 2,
                "disposable_verified": True,
            }
        )
    return rows


def cleanup_state(m, media=True, allow_owned_r5_databases=False):
    from .systemic_support import cleanup_media, preflight

    preflight()
    from .systemic_guards import WORKERS

    require(not any(p.poll() is None for p in WORKERS), "orphan owned worker")
    # Child-process registries are process-local. Independently inspect the
    # known test-worker launch modules after each executor has exited.
    modules = (
        "tests.systemic_worker",
        "tests.systemic_x01_bootstrap",
        "tests.systemic_history_bootstrap",
        "tests.observability_worker",
        "tests.observability_x01_worker",
        "tests.systemic_f07_bootstrap",
    )
    owned = []
    inventory_path = Path(m["root"]) / "owned-worker-pids.jsonl"
    if inventory_path.exists():
        owned = [
            json.loads(line)
            for line in inventory_path.read_text(encoding="utf-8").splitlines()
        ]
    for ready in Path(m["root"]).glob("worker-*.ready"):
        row = json.loads(ready.read_text(encoding="utf-8"))
        owned.append({"pid": row["pid"], "module": "tests.systemic_worker"})
    owned_pids = {r["pid"] for r in owned}
    if os.name == "nt":
        inventory = subprocess.check_output(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "Get-CimInstance Win32_Process -Filter \"Name='python.exe' OR Name='pythonw.exe'\" | Select-Object ProcessId,CommandLine | ConvertTo-Json -Compress",
            ],
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
        processes = json.loads(inventory) if inventory.strip() else []
        if isinstance(processes, dict):
            processes = [processes]
        live = [
            p["ProcessId"]
            for p in processes
            if p["ProcessId"] in owned_pids
            and any(module in (p.get("CommandLine") or "") for module in modules)
        ]
    else:
        live = []
        for entry in Path("/proc").glob("[0-9]*/cmdline"):
            try:
                command = (
                    entry.read_bytes().replace(b"\0", b" ").decode(errors="replace")
                )
                if int(entry.parent.name) in owned_pids and any(
                    module in command for module in modules
                ):
                    live.append(int(entry.parent.name))
            except (FileNotFoundError, PermissionError, ProcessLookupError):
                continue
    require(not live, "live test-worker process after executor exit")
    import psycopg

    with psycopg.connect(
        host="127.0.0.1",
        port=m["pg_port"],
        dbname="bk023",
        user="bk023",
        password=m["run"],
        connect_timeout=5,
    ) as connection:
        databases = [
            r[0]
            for r in connection.execute(
                "SELECT datname FROM pg_database WHERE datname LIKE 'test_%'"
            )
        ]
    if allow_owned_r5_databases:
        from .systemic_r5 import TEST

        require(m.get("profile") == "r5-f07", "R5-only external database cleanup")
        require(
            set(databases) <= {TEST, TEST + "_restore"}, "R5 unknown database residue"
        )
    else:
        require(not databases, "test database residue")
    state = {
        "workers_alive": 0,
        "independent_worker_process_inventory": "zero live matching owned PID and known worker launch module",
        "tracked_worker_pids": len(owned_pids),
        "test_databases": databases,
    }
    if m.get("profile") not in {"pg-only", "ci-pg", "r5-f07"}:
        import redis

        with redis.Redis.from_url(
            os.environ["BK023_BROKER"], socket_timeout=5
        ) as client:
            state.update(
                unacked=client.hlen("unacked"),
                unacked_index=client.zcard("unacked_index"),
                broker_keys=client.dbsize(),
            )
            require(
                state["unacked"] == state["unacked_index"] == state["broker_keys"] == 0,
                "broker residue",
            )
        with redis.Redis.from_url(
            os.environ["BK023_CACHE"], socket_timeout=5
        ) as client:
            state["cache_keys"] = client.dbsize()
            require(state["cache_keys"] == 0, "cache residue")
    if media:
        cleanup_media()
    state["media_empty"] = not any((Path(m["root"]) / "media").iterdir())
    require(state["media_empty"], "media residue")
    return state


def execute(
    ev, name, command, *, pytest=False, node=False, timeout=900, watchdog=False
):
    directory = ev.directory / name
    directory.mkdir()
    raw = Path(ev.private) / f"{name}.log"
    start = time.monotonic()
    env = dict(
        os.environ,
        PYTHONPATH=str(ROOT / "backend"),
        PYTHONIOENCODING="utf-8",
        PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
    )
    if env.get("BK023_PROFILE") == "R5":
        # Historical mutation controls launch nested pytest without -p. Keep
        # autoload closed while explicitly carrying the required Django plugin
        # into those children, as well as the primary executor.
        env["PYTEST_PLUGINS"] = "pytest_django.plugin"
    env.pop("BK023_R5_CLAIM", None)
    env.pop("BK023_R5_ROLE", None)
    if env.get("BK023_PROFILE") == "R5" and name in {
        "global-collection",
        "global-execution",
    }:
        env["BK023_R5_CLAIM"] = ev.data["run_id"]
        env["BK023_R5_ROLE"] = "collect" if name == "global-collection" else "execute"
        from .systemic_round import controlled_environment

        env = controlled_environment(env)
    code = 3
    watchdog_proof = None
    with raw.open("w", encoding="utf-8") as log:
        try:
            if watchdog:
                if env.get("BK023_R5_ROLE") == "execute":
                    from .systemic_round import supervised_run as watched_run
                else:
                    from .systemic_watchdog import watched_run

                code, watchdog_proof = watched_run(
                    command, cwd=ROOT, env=env, stdout=log, timeout=timeout
                )
            else:
                process = subprocess.run(
                    command,
                    cwd=ROOT,
                    env=env,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    stdin=subprocess.DEVNULL
                    if env.get("BK023_R5_ROLE") == "collect"
                    else None,
                    timeout=timeout,
                )
                code = process.returncode
        except subprocess.TimeoutExpired:
            # Never classify a timeout as a test success. Owned child workers
            # are checked by cleanup, which refuses destructive DB operations.
            log.write("\nENV executor deadline\n")
    duration = time.monotonic() - start
    private_executor = Path(ev.private) / (name + "-executor")
    if pytest and (private_executor / "pytest-results.json").exists():
        data = json.loads(
            sanitize(
                (private_executor / "pytest-results.json").read_text(encoding="utf-8")
            )
        )
        (directory / "pytest-results.json").write_text(
            json.dumps(data, indent=2), encoding="utf-8"
        )
        # JUnit is the executor's real XML, sanitized only for private paths.
        xml = private_executor / "pytest.xml"
        if xml.exists():
            public_xml = directory / "pytest.xml"
            public_xml.write_text(
                sanitize(xml.read_text(encoding="utf-8")), encoding="utf-8"
            )
            ET.parse(public_xml)
        mapping = private_executor / "r5-boundary.json"
        if mapping.exists():
            value = json.loads(sanitize(mapping.read_text(encoding="utf-8")))
            (directory / "r5-boundary.json").write_text(
                json.dumps(value, indent=2), encoding="utf-8"
            )
            data["adaptations"] = [value]
        if watchdog_proof and watchdog_proof["timed_out"]:
            external_junit(
                directory / "watchdog.xml",
                "external watchdog",
                [
                    {
                        "nodeid": "owned executor deadline",
                        "status": "errors",
                        "diagnostic": "Owned process tree exceeded its execution budget; pytest results are incomplete",
                    }
                ],
                duration,
            )
            data.setdefault("counts", {})["errors"] = (
                data.get("counts", {}).get("errors", 0) + 1
            )
            data["incomplete_execution"] = True
    elif node:
        data = {"results": []}
        try:
            tree = ET.fromstring(raw.read_text(encoding="utf-8"))
            for case in tree.iter("testcase"):
                status = (
                    "failed"
                    if case.find("failure") is not None
                    else "errors"
                    if case.find("error") is not None
                    else "skipped"
                    if case.find("skipped") is not None
                    else "passed"
                )
                data["results"].append({"nodeid": case.get("name"), "status": status})
            (directory / "node.xml").write_text(
                sanitize(raw.read_text(encoding="utf-8")), encoding="utf-8"
            )
        except ET.ParseError:
            data["results"] = [
                {
                    "nodeid": name,
                    "status": "errors",
                    "diagnostic": "Node did not produce complete JUnit",
                }
            ]
            code = code or 3
        data["counts"] = {
            key: sum(r["status"] == key for r in data["results"])
            for key in ("passed", "failed", "errors", "skipped")
        }
    else:
        rows = [
            {
                "nodeid": name,
                "status": "passed" if code == 0 else "errors",
                "diagnostic": "external command exit " + str(code),
            }
        ]
        external_junit(directory / "command.xml", name, rows, duration)
        data = {
            "results": rows,
            "counts": {"passed": int(code == 0), "errors": int(code != 0)},
        }
    result = {
        **data,
        "name": name,
        "executor": "pytest" if pytest else "node:test" if node else "command",
        "exit_code": code,
        "duration_seconds": duration,
        **({"watchdog": watchdog_proof} if watchdog_proof else {}),
        **({"pytest_exit_code": data.get("exit_code")} if pytest else {}),
    }
    ev.data["processes"].append(result)
    print(f"{name}: exit={code} counts={result.get('counts', {})}", flush=True)
    return code


def pytest_command(
    ev,
    name,
    selected,
    *,
    regression=False,
    native=False,
    reverse=False,
    collect=False,
    r5=False,
):
    return [
        sys.executable,
        "-m",
        "tests.run_systemic",
        "--manifest",
        os.environ["BK023_MANIFEST"],
        "--evidence-dir",
        str(Path(ev.private) / (name + "-executor")),
        *(["--regression"] if regression else []),
        *(["--native-settings"] if native else []),
        *(["--reverse"] if reverse else []),
        *(["--r5-adapter", "--r5-global"] if r5 else []),
        *(
            ["--default-marker", "--allow-historical-skips"]
            if r5 and not collect
            else []
        ),
        *(
            ["--collect-only", "--allow-historical-skips", "--default-marker"]
            if collect
            else []
        ),
        *selected,
    ]


def probe_port(port):
    """Raise OSError when another process holds the fixed loopback port."""
    with socket.socket() as probe:
        if os.name == "nt":
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        elif sys.platform == "linux":
            # Like the smoke servers, ignore TIME_WAIT left by the previous one.
            # Linux still refuses a port with an active listener.
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        probe.bind(("127.0.0.1", port))


def legacy_smoke(ev, kind):
    from .systemic_provider import allow_test_port
    from .systemic_support import preflight

    panel = kind == "panel"
    ports = [8098] if panel else [8000, 8081, 8082]
    for port in ports:
        allow_test_port(port)
        probe_port(port)
    preflight()
    name = "smoke-" + kind
    path = ev.directory / name
    path.mkdir()
    server_log = Path(ev.private) / (name + "-server.log")
    start = time.monotonic()
    code = 3
    cleanup = False
    cleanup_error = None
    raw = Path(ev.private) / (name + ".log")
    with server_log.open("w", encoding="utf-8") as log:
        server = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "tests.systemic_legacy_browser",
                "--manifest",
                os.environ["BK023_MANIFEST"],
                "--kind",
                "panel" if panel else "widget",
            ],
            cwd=ROOT,
            env=dict(
                os.environ, PYTHONPATH=str(ROOT / "backend"), PYTHONIOENCODING="utf-8"
            ),
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            deadline = time.monotonic() + 120
            while "ready:" not in server_log.read_text(encoding="utf-8"):
                require(server.poll() is None, "legacy server exited")
                require(time.monotonic() < deadline, "legacy server readiness deadline")
                time.sleep(0.1)
            with raw.open("w", encoding="utf-8") as output:
                code = subprocess.run(
                    ["node", str(ROOT / f"backend/tests/js/{kind}-browser-smoke.mjs")],
                    env=os.environ.copy(),
                    stdout=output,
                    stderr=subprocess.STDOUT,
                    timeout=180,
                ).returncode
        finally:
            route = "/__panel_shutdown__/" if panel else "/__smoke__/shutdown/"
            try:
                urllib.request.urlopen(
                    f"http://127.0.0.1:{ports[0]}{route}", timeout=5
                ).read()
                server.wait(timeout=30)
                cleanup = server.returncode == 0
            except Exception as error:
                # Preserve the executor's actual checks even if shutdown fails.
                cleanup_error = sanitize(str(error))
            finally:
                if server.poll() is None:
                    server.terminate()
                    server.wait(timeout=10)
    rows = []
    for line in raw.read_text(encoding="utf-8").splitlines() if raw.exists() else []:
        if line.startswith(("PASS ", "FAIL ", "PASS:")):
            rows.append(
                {
                    "nodeid": line[5:].split(": Expected values")[0],
                    "status": "failed" if line.startswith("FAIL ") else "passed",
                }
            )
    require(rows, "legacy smoke produced no results")
    if code and not any(r["status"] == "failed" for r in rows):
        rows.append({"nodeid": "executor exit", "status": "errors"})
    external_junit(path / "smoke.xml", name, rows, time.monotonic() - start)
    counts = {
        key: sum(r["status"] == key for r in rows)
        for key in ("passed", "failed", "errors", "skipped")
    }
    ev.data["processes"].append(
        {
            "name": name,
            "executor": "Chrome/CDP historical smoke",
            "results": rows,
            "counts": counts,
            "exit_code": code,
            "duration_seconds": time.monotonic() - start,
            "server_cleanup": cleanup,
            **({"server_cleanup_error": cleanup_error} if cleanup_error else {}),
        }
    )
    require(cleanup, "legacy server cleanup failed")
    return code


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=SELECTIONS, required=True)
    parser.add_argument("--manifest")
    parser.add_argument(
        "--output", required=True, help="new evidence directory; refuses overwrite"
    )
    parser.add_argument("--reverse", action="store_true")
    parser.add_argument("--describe", action="store_true")
    args = parser.parse_args()
    if args.profile == "R5":
        os.umask(0o077)
    os.environ["BK023_PROFILE"] = args.profile
    if args.describe:
        print(
            json.dumps(
                {
                    "profile": args.profile,
                    "selected": SELECTIONS[args.profile],
                    "serial": True,
                },
                indent=2,
            )
        )
        return 0
    if args.reverse and args.profile != "R3":
        parser.error("--reverse is reserved for comparable R3 selections")
    ev = RunEvidence(
        Path(args.output).resolve(), args.profile, SELECTIONS[args.profile]
    )
    ev.private = ROOT / "docs/bk-023-evidence/local-only/p4" / ev.data["run_id"]
    ev.private.mkdir(parents=True)
    ev.data["order"] = "reverse" if args.reverse else "forward"
    code = 0
    m = None
    r5_handlers = {}
    try:
        if args.profile == "R1":
            # No Django plugin, no conftest, no settings import and no services.
            ev.data.update(
                preflight="passed: no services required", cleanup="not_applicable"
            )
            empty = ev.private / "pytest.ini"
            empty.write_text("[pytest]\n")
            directory = Path(ev.private) / "contracts-executor"
            directory.mkdir()
            script = (
                "import pytest;from tests.systemic_evidence import PytestEvidence;raise SystemExit(pytest.main("
                + repr(
                    [
                        "-c",
                        str(empty),
                        "--rootdir",
                        str(ROOT),
                        "--noconftest",
                        "-v",
                        "--tb=short",
                        "--junitxml=" + str(directory / "pytest.xml"),
                        *R1,
                    ]
                )
                + ",plugins=[PytestEvidence("
                + repr(str(directory / "pytest-results.json"))
                + ")]))"
            )
            # Raw pytest XML stays private even if execution is interrupted.
            code = max(
                code,
                execute(ev, "contracts", [sys.executable, "-c", script], pytest=True),
            )
            code = max(
                code,
                execute(
                    ev,
                    "source-contracts",
                    [
                        sys.executable,
                        "-m",
                        "tests.verify_bk022_sources",
                        "--current",
                        "bk024",
                    ],
                ),
            )
            scripts = sorted(
                str(p.relative_to(ROOT))
                for p in (ROOT / "backend/tests/js").glob("*.test.mjs")
            )
            code = max(
                code,
                execute(
                    ev,
                    "javascript",
                    ["node", "--test", "--test-reporter=junit", *scripts],
                    node=True,
                ),
            )
        else:
            if args.profile == "R4":
                require_chrome(os.environ)
                require(
                    not os.environ.get("CLARUS_BROWSER_RENDERER_REF"),
                    "R4 requires current renderers without historical override",
                )
            require(args.manifest, "explicit owned manifest required")
            from .systemic_provider import install
            from .systemic_support import configure, preflight

            m = configure(args.manifest)
            require(
                (args.profile == "R5") == (m.get("profile") == "r5-f07"),
                "R5 resource identity cannot enter another profile",
            )
            if args.profile == "R5":
                from .systemic_round import (
                    install_supervisor_handlers,
                    validate_current_round,
                )

                r5_handlers = install_supervisor_handlers()
                validate_current_round(
                    ROOT, m, os.environ, claim_id=ev.data["run_id"], phase="claim"
                )
            if args.profile == "R2" and m.get("profile") not in {
                "ci-pg",
                "pg-only",
            }:
                m = {**m, "profile": "pg-only"}
                path = ev.private / "pg-only-manifest.json"
                path.write_text(json.dumps(m))
                m = configure(path)
            install(m)
            preflight()
            ev.data["services"] = service_evidence(m)
            ev.data["preflight"] = "passed"
            if args.profile == "R2":
                code = execute(
                    ev,
                    "postgres",
                    pytest_command(ev, "postgres", R2, regression=True, native=True),
                    pytest=True,
                )
            elif args.profile == "R3":
                require(
                    m.get("profile") not in {"ci-pg", "pg-only"},
                    "R3 requires owned Redis",
                )
                os.environ["CLARUS_INTEGRATION_BROKER_URL"] = os.environ["BK023_BROKER"]
                os.environ["CLARUS_SECURITY_TEST_CACHE_URL"] = os.environ["BK023_CACHE"]
                require_integrations(os.environ)
                # Reverse phase order AND actual collected item order.
                phases = [
                    ("systemic", R3_SYSTEMIC, False),
                    ("historical-integration", R3_HISTORY, True),
                ]
                for name, selected, regression in (
                    reversed(phases) if args.reverse else phases
                ):
                    code = max(
                        code,
                        execute(
                            ev,
                            name,
                            pytest_command(
                                ev,
                                name,
                                selected,
                                regression=regression,
                                reverse=args.reverse,
                            ),
                            pytest=True,
                            timeout=1200,
                        ),
                    )
                    if code:
                        ev.data["halted_after_executor_failure"] = True
                        break
            elif args.profile == "R4":
                require_chrome(os.environ)
                for kind in ("widget", "feedback", "panel"):
                    code = max(code, legacy_smoke(ev, kind))
                code = max(
                    code,
                    execute(
                        ev,
                        "systemic-browser",
                        pytest_command(
                            ev, "systemic-browser", [TESTS + "test_systemic_browser.py"]
                        ),
                        pytest=True,
                    ),
                )
                ev.data["limitations"].append(
                    "Original Feedback/Panel failures remain real; D-14 pending. See legacy-triage.json. Missing downstream keyboard checks are not counted as passed."
                )
            else:
                # Inventory/collection is safe. Execution is refused if the
                # unchanged global suite can target a fixed foreign container.
                code = execute(
                    ev,
                    "global-collection",
                    pytest_command(
                        ev,
                        "global-collection",
                        ["backend/tests"],
                        regression=True,
                        native=True,
                        collect=True,
                        r5=True,
                    ),
                    pytest=True,
                )
                from .systemic_round import finish_collection

                finish_collection(os.environ, ev.data["run_id"], code)
                require(code == 0, "R5 collection failed; no test execution")
                ev.data["processes"][-1]["inventory_only"] = True
                ev.data["collection_counts"] = ev.data["processes"][-1]["counts"]
                from .systemic_r5 import prepare_global_execution

                ev.data["global_inventory"] = prepare_global_execution(ev, m)
                validate_current_round(
                    ROOT, m, os.environ, claim_id=ev.data["run_id"], phase="admit"
                )
                code = execute(
                    ev,
                    "global-execution",
                    pytest_command(
                        ev,
                        "global-execution",
                        ["backend/tests"],
                        regression=True,
                        native=True,
                        r5=True,
                    ),
                    pytest=True,
                    timeout=10800,
                    watchdog=True,
                )
    except Exception as error:
        code = 3 if code == 0 else code
        ev.data["preflight_error"] = sanitize(str(error))
        if ev.data["preflight"] == "pending":
            ev.data["preflight"] = "rejected"
        external_junit(
            ev.directory / "environment.xml",
            args.profile,
            [{"nodeid": "environment", "status": "errors", "diagnostic": str(error)}],
            time.monotonic() - ev.start,
        )
        ev.data["processes"].append(
            {
                "name": "environment",
                "executor": "profile preflight",
                "exit_code": 3,
                "counts": {"errors": 1},
                "results": [
                    {
                        "nodeid": "environment",
                        "status": "errors",
                        "diagnostic": sanitize(str(error)),
                    }
                ],
            }
        )
        ev.data["limitations"].append(sanitize(str(error)))
        print(sanitize(str(error)), file=sys.stderr)
    finally:
        if r5_handlers:
            from .systemic_round import restore_supervisor_handlers

            restore_supervisor_handlers(r5_handlers)
        if args.profile == "R5":
            if r5_handlers:
                from .systemic_round import finish_supervisor

                try:
                    finish_supervisor(os.environ, ev.data["run_id"], code or 3)
                except Exception as error:
                    ev.data["cleanup_blocked"] = sanitize(str(error))
                    code = 3 if code == 0 else code
            ev.data["cleanup"] = "deferred: explicit post-supervisor reconciliation"
        elif m is not None and ev.data["preflight"] == "passed":
            try:
                ev.data["cleanup_invariants"] = cleanup_state(m)
                ev.data["services_after"] = service_evidence(m)
                require(
                    ev.data["services_after"] == ev.data["services"],
                    "service identity changed",
                )
                ev.data["cleanup"] = (
                    "passed; services retained for consecutive runs, caller owns final disposal"
                )
            except Exception as error:
                ev.data["cleanup"] = "failed: " + sanitize(str(error))
                external_junit(
                    ev.directory / "cleanup.xml",
                    args.profile,
                    [
                        {
                            "nodeid": "cleanup",
                            "status": "errors",
                            "diagnostic": str(error),
                        }
                    ],
                    0,
                )
                ev.data["processes"].append(
                    {
                        "name": "cleanup",
                        "executor": "resource invariants",
                        "exit_code": 3,
                        "counts": {"errors": 1},
                        "results": [{"nodeid": "cleanup", "status": "errors"}],
                    }
                )
                code = 3
        elif args.profile != "R1":
            ev.data["cleanup"] = "not_attempted: preflight rejected"
    return ev.finish(code)
