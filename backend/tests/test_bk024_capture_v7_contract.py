import pytest

from . import bk024_capture_v6_contract as previous
from . import bk024_capture_v7_contract as current
from . import ef06_support as historical
from . import verify_bk022_sources as verifier


def test_candidate_inventory():
    before, after = previous.read_contract(), current.read_contract()
    assert before.keys() == after.keys()
    assert {k for k in before if before[k] != after[k]} == {"version", "files"}
    assert before["files"].keys() == after["files"].keys()
    assert {p for p in before["files"] if before["files"][p] != after["files"][p]} == {
        "Dockerfile",
        ".dockerignore",
    }
    sources = current.working_sources()
    current.guard_sources(sources)
    for path in ("Dockerfile", ".dockerignore"):
        with pytest.raises(AssertionError, match="protected blob changed"):
            current.guard_sources(sources | {path: sources[path] + b"\n"})


def test_frozen_v7_verifies_its_reviewed_commit():
    baseline = verifier.BK024_V7_BASELINE
    assert historical.git("merge-base", "--is-ancestor", baseline, "HEAD") == b""
    assert current.guard_sources(verifier.historical_v7_sources())["sha256"] == (
        "565adb78a2d5da8eabacecae8d47373c210b3f468a9306101fff33b1f2744eab"
    )
