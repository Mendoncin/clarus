"""Candidate BK-024 P7 source inventory and immutable P6-E5 baseline."""

import json

from . import bk022_capture_contract as discovery
from . import bk024_capture_v5_contract as previous
from . import bk024_dynamic_v3
from . import ef06_support as historical

VERSION = "clarus.capture-source/bk-024/6"
KIND = previous.KIND
# Reviewed commit that froze BK-024/5.
BK024_V5_BASELINE = "d43795777355b9021f2c7b122d5d94fe7db0ece6"
CONTRACT_SHA256 = "c9e37d5ac4696f5153dac7ea0a6501ed4158a7480c4c69f9d83af75fc37252e6"
MANIFEST = previous.MANIFEST.with_name("bk024_capture_v6.json")
ROOTS = previous.ROOTS
FILES = previous.FILES


def historical_v5_sources():
    sources = historical.git_sources(BK024_V5_BASELINE)
    for path in previous.FILES:
        sources[path] = historical.git("show", f"{BK024_V5_BASELINE}:{path}")
    manifest_path = previous.MANIFEST.relative_to(historical.ROOT).as_posix()
    previous.read_contract()
    assert (
        historical.sha(
            historical.git("show", f"{BK024_V5_BASELINE}:{manifest_path}").replace(
                b"\r\n", b"\n"
            )
        )
        == previous.CONTRACT_SHA256
    ), "BK-024/5 frozen manifest changed"
    return sources


def working_sources():
    return previous.working_sources()


def inventory(sources):
    python_sources = discovery.closure(sources, roots=ROOTS)
    return python_sources | set(FILES), bk024_dynamic_v3.inventory(
        sources, python_sources
    )


def read_contract():
    raw = MANIFEST.read_bytes().replace(b"\r\n", b"\n")
    assert historical.sha(raw) == CONTRACT_SHA256, "BK-024/6 contract digest mismatch"
    contract = json.loads(raw)
    assert contract["version"] == VERSION and contract["kind"] == KIND
    assert tuple(contract["roots"]) == ROOTS, "BK-024/6 roots changed"
    assert tuple(contract["explicit_files"]) == FILES, "BK-024/6 explicit files changed"
    return contract


def guard_sources(sources, *, version=VERSION):
    assert version == VERSION, "unknown BK-024/6 capture contract"
    contract = read_contract()
    for path, digest in contract["files"].items():
        assert path in sources, "missing BK-024/6 protected file: " + path
        assert historical.sha(sources[path]) == digest, (
            "BK-024/6 protected blob changed: " + path
        )
    paths, references = inventory(sources)
    assert paths == set(contract["files"]), "BK-024/6 dependency inventory changed"
    assert references == contract["dynamic_references"], (
        "BK-024/6 dynamic reference inventory changed"
    )
    return {"version": VERSION, "sha256": CONTRACT_SHA256, "kind": KIND}
