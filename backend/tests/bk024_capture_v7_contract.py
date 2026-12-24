"""Candidate BK-024 F3C source inventory."""

import json

from . import bk022_capture_contract as discovery
from . import bk024_capture_v6_contract as previous
from . import bk024_dynamic_v3
from . import ef06_support as historical

VERSION = "clarus.capture-source/bk-024/7"
KIND = previous.KIND
CONTRACT_SHA256 = "565adb78a2d5da8eabacecae8d47373c210b3f468a9306101fff33b1f2744eab"
MANIFEST = previous.MANIFEST.with_name("bk024_capture_v7.json")
ROOTS = previous.ROOTS
FILES = previous.FILES


def working_sources():
    return previous.working_sources()


def inventory(sources):
    python_sources = discovery.closure(sources, roots=ROOTS)
    return python_sources | set(FILES), bk024_dynamic_v3.inventory(
        sources, python_sources
    )


def read_contract():
    raw = MANIFEST.read_bytes().replace(b"\r\n", b"\n")
    assert historical.sha(raw) == CONTRACT_SHA256, "BK-024/7 contract digest mismatch"
    contract = json.loads(raw)
    assert contract["version"] == VERSION and contract["kind"] == KIND
    assert tuple(contract["roots"]) == ROOTS, "BK-024/7 roots changed"
    assert tuple(contract["explicit_files"]) == FILES, "BK-024/7 explicit files changed"
    baseline = previous.read_contract()
    assert contract.keys() == baseline.keys(), "BK-024/7 manifest fields changed"
    assert {key for key in contract if contract[key] != baseline[key]} == {
        "version",
        "files",
    }
    assert contract["files"].keys() == baseline["files"].keys(), (
        "BK-024/7 protected inventory changed"
    )
    assert {
        path
        for path in baseline["files"]
        if contract["files"][path] != baseline["files"][path]
    } == {"Dockerfile", ".dockerignore"}, "BK-024/7 exceeds authorized source changes"
    return contract


def guard_sources(sources, *, version=VERSION):
    assert version == VERSION, "unknown BK-024/7 capture contract"
    contract = read_contract()
    for path, digest in contract["files"].items():
        assert path in sources, "missing BK-024/7 protected file: " + path
        assert historical.sha(sources[path]) == digest, (
            "BK-024/7 protected blob changed: " + path
        )
    paths, references = inventory(sources)
    assert paths == set(contract["files"]), "BK-024/7 dependency inventory changed"
    assert references == contract["dynamic_references"], (
        "BK-024/7 dynamic reference inventory changed"
    )
    return {"version": VERSION, "sha256": CONTRACT_SHA256, "kind": KIND}
