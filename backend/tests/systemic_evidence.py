"""D-13 evidence shared by the existing runner and its named profiles.

Raw executor output is private. Public results retain executor statuses, not
inferred successes. Digests exclude the summary itself to avoid hash cycles.
"""

import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import uuid
import xml.etree.ElementTree as ET
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from time import monotonic

import pytest


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def source_inventory(root):
    """Static candidate identity, including the browser's local UI inputs.

    This proves file bytes, not which response a running browser received.
    Historical capture manifests remain separate and immutable.
    """
    root = Path(root)
    paths = set()
    for base, pattern in (
        (root / "backend", "*.py"),
        (root / "backend/tests/js", "*.mjs"),
        (root / ".github/workflows", "*.yml"),
        (root / "backend/apps/conversations/evaluation_unicode", "*.json"),
    ):
        paths.update(p for p in base.rglob(pattern) if p.is_file())
    for base in (root / "backend/apps", root / "backend"):
        for directory in ("static", "templates"):
            for folder in base.rglob(directory):
                if folder.is_dir():
                    paths.update(p for p in folder.rglob("*") if p.is_file())
    return {
        p.relative_to(root).as_posix(): sha(p)
        for p in sorted(paths)
        if "__pycache__" not in p.parts
    }


def assertion_detected(result, expected):
    """Only an executed call-phase assertion, never a source/log substring."""
    return (
        result.get("exit_code") == 1
        and result.get("counts", {}).get("errors") == 0
        and any(
            row.get("phase") == "call"
            and row.get("status") == "failed"
            and row.get("exception_message", "").splitlines()[0]
            == "AssertionError: " + expected
            for row in result.get("reports", [])
            if row.get("exception_message")
        )
    )


def sanitize(value):
    value = str(value)
    roots = [str(Path(__file__).resolve().parents[2]), os.environ.get("TEMP", "")]
    try:
        m = json.loads(Path(os.environ["BK023_MANIFEST"]).read_text(encoding="utf-8"))
        roots += [m["root"], m["run"]]
    except (KeyError, OSError, ValueError):
        pass
    for root in sorted(filter(None, roots), key=len, reverse=True):
        value = value.replace(root, "[private]").replace(
            root.replace("\\", "/"), "[private]"
        )
    value = re.sub(r"[A-Za-z]:[\\/][^\s\"']+", "[private-path]", value)
    # Nested pytest can print relative Windows 8.3 temp paths, including
    # doubled separators inside JSON. They have no absolute drive prefix.
    value = re.sub(
        r"(?:\.\.[\\/]+)+[^\s\"']*AppData[\\/]+Local[\\/]+Temp[\\/]+[^\s\"']+",
        "[private-path]",
        value,
        flags=re.IGNORECASE,
    )
    return value


def environment():
    packages = {}
    for name in (
        "Django",
        "pytest",
        "pytest-django",
        "psycopg",
        "pgvector",
        "celery",
        "kombu",
        "redis",
        "openai",
    ):
        try:
            packages[name] = version(name)
        except PackageNotFoundError:
            packages[name] = "unavailable"
    return {
        "os": platform.system(),
        "python": platform.python_version(),
        "node": subprocess.check_output(["node", "--version"], text=True).strip()
        if shutil.which("node")
        else "unavailable (not required by PG-only profile)",
        "packages": packages,
    }


def external_junit(path, name, rows, seconds):
    counts = {
        key: sum(row["status"] == key for row in rows)
        for key in ("passed", "failed", "errors", "skipped")
    }
    suite = ET.Element(
        "testsuite",
        name=name,
        tests=str(len(rows)),
        failures=str(counts["failed"]),
        errors=str(counts["errors"]),
        skipped=str(counts["skipped"]),
        time=str(round(seconds, 6)),
    )
    for row in rows:
        case = ET.SubElement(suite, "testcase", classname=name, name=row["nodeid"])
        tag = {"failed": "failure", "errors": "error", "skipped": "skipped"}.get(
            row["status"]
        )
        if tag:
            ET.SubElement(
                case, tag, message=sanitize(row.get("diagnostic", row["status"]))
            )
    ET.ElementTree(suite).write(path, encoding="utf-8", xml_declaration=True)


class PytestEvidence:
    def __init__(self, path, reverse=False):
        self.path = Path(path)
        self.reverse = reverse
        self.selected, self.deselected, self.reports = [], [], []
        self.collected = 0
        self.last_checkpoint = monotonic()

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_collection_modifyitems(self, items):
        yield
        if self.reverse:
            items.reverse()
        self.selected = [item.nodeid for item in items]

    def pytest_deselected(self, items):
        self.deselected += [item.nodeid for item in items]

    def pytest_collectreport(self, report):
        if report.failed or report.skipped:
            self.reports.append(
                {
                    "nodeid": report.nodeid,
                    "phase": "collection",
                    "status": "errors" if report.failed else "skipped",
                }
            )

    def pytest_runtest_logreport(self, report):
        row = {
            "nodeid": report.nodeid,
            "phase": report.when,
            "status": report.outcome,
            "seconds": report.duration,
        }
        if report.failed:
            # reprcrash is the actual raised exception, never printed source.
            crash = getattr(report.longrepr, "reprcrash", None)
            row["exception_message"] = sanitize(
                crash.message if crash else "executor failure"
            )
            row["location"] = sanitize(crash.path) if crash else None
            row["line"] = crash.lineno if crash else None
        self.reports.append(row)
        if report.when == "call" and monotonic() - self.last_checkpoint >= 30:
            self.write_result(None)
            self.last_checkpoint = monotonic()

    def pytest_sessionfinish(self, session, exitstatus):
        self.collected = session.testscollected
        self.write_result(int(exitstatus))

    def write_result(self, exitstatus):
        nodes = []
        for nodeid in dict.fromkeys(
            [*self.selected, *(r["nodeid"] for r in self.reports)]
        ):
            reports = [r for r in self.reports if r["nodeid"] == nodeid]
            if any(
                r["status"] == "errors"
                or (r["status"] == "failed" and r["phase"] != "call")
                for r in reports
            ):
                status = "errors"
            elif any(r["status"] == "failed" for r in reports):
                status = "failed"
            elif any(r["status"] == "skipped" for r in reports):
                status = "skipped"
            elif any(r["phase"] == "call" and r["status"] == "passed" for r in reports):
                status = "passed"
            else:
                status = "not_run"
            nodes.append({"nodeid": nodeid, "status": status})
        temporary = self.path.with_suffix(".json.tmp")
        temporary.write_text(
            json.dumps(
                {
                    "executor": "pytest",
                    "exit_code": exitstatus,
                    "complete": exitstatus is not None,
                    "collected": self.collected,
                    "total_collected_before_deselection": len(self.selected)
                    + len(self.deselected),
                    "selected": self.selected,
                    "deselected": self.deselected,
                    "counts": {
                        **{
                            key: sum(n["status"] == key for n in nodes)
                            for key in (
                                "passed",
                                "failed",
                                "errors",
                                "skipped",
                                "not_run",
                            )
                        },
                        "deselected": len(self.deselected),
                    },
                    "results": nodes,
                    "reports": self.reports,
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        os.replace(temporary, self.path)


class RunEvidence:
    def __init__(self, directory, profile, selected):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=False)
        self.start = monotonic()
        root = Path(__file__).resolve().parents[2]
        self.data = {
            "schema": "clarus.systemic-evidence/1",
            "profile": profile,
            "run_id": uuid.uuid4().hex,
            "head": subprocess.check_output(
                ["git", "rev-parse", "HEAD"], cwd=root, text=True
            ).strip(),
            "source": "working tree; see source-sha256.json",
            "environment": environment(),
            "selected": selected,
            "preflight": "pending",
            "cleanup": "not_started",
            "services": [],
            "processes": [],
            "limitations": [],
            "counts_overlap": "Per-profile counts must not be summed as unique tests.",
        }
        sources = source_inventory(root)
        (self.directory / "source-sha256.json").write_text(
            json.dumps(sources, indent=2), encoding="utf-8"
        )

    def finish(self, code):
        self.data.update(
            exit_code=code, duration_seconds=round(monotonic() - self.start, 6)
        )
        counts = dict.fromkeys(
            ("passed", "failed", "errors", "skipped", "deselected", "not_run"), 0
        )
        for process in self.data["processes"]:
            if process.get("inventory_only"):
                continue
            for key in counts:
                counts[key] += process.get("counts", {}).get(key, 0)
        self.data["counts"] = counts
        self.data["artifacts"] = {
            p.relative_to(self.directory).as_posix(): sha(p)
            for p in self.directory.rglob("*")
            if p.is_file() and p.name != "summary.json"
        }
        (self.directory / "summary.json").write_text(
            json.dumps(self.data, indent=2, ensure_ascii=True), encoding="utf-8"
        )
        return code
