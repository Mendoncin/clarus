"""Pytest plugin: collected inventory and outcome per node ID, as JSON lines."""

import json
import os
from pathlib import Path

# Some tests replace json.dumps. Keep an encoder of our own.
_encode = json.JSONEncoder().encode
OUTPUT = Path(os.environ["CLARUS_CI_RECORD"])


def _write(name, value):
    with (OUTPUT / name).open("a", encoding="utf-8") as stream:
        stream.write(_encode(value) + "\n")


def pytest_deselected(items):
    for item in items:
        _write("deselected.jsonl", item.nodeid)


def pytest_collection_finish(session):
    for item in session.items:
        _write("selected.jsonl", item.nodeid)


def pytest_runtest_logreport(report):
    if report.when == "call" or report.outcome != "passed":
        skipped = report.skipped and isinstance(report.longrepr, tuple)
        _write(
            "results.jsonl",
            {
                "id": report.nodeid,
                "when": report.when,
                "outcome": report.outcome,
                "reason": str(report.longrepr[2]) if skipped else None,
                "seconds": round(report.duration, 3),
            },
        )


def pytest_sessionfinish(session, exitstatus):
    _write("finish.jsonl", {"exit": int(exitstatus)})
