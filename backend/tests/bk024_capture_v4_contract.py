"""Candidate BK-024 P5 source inventory and immutable P4 baseline."""

import json

from . import bk022_capture_contract as discovery
from . import bk024_capture_v3_contract as previous
from . import bk024_dynamic_v3
from . import ef06_support as historical

VERSION = "clarus.capture-source/bk-024/4"
KIND = previous.KIND
BK024_V3_BASELINE = "6705839aea676d281b3634cb8adc44895e499fea"
CONTRACT_SHA256 = "d690da024c8ec91bf37f0a566014379db3734c141ead4b67a45c79b189d8e2a5"
MANIFEST = previous.MANIFEST.with_name("bk024_capture_v4.json")
ROOTS = (
    *previous.ROOTS,
    "backend/apps/documents/management/commands/cleanup_document_objects.py",
    "backend/apps/documents/migrations/0009_private_document_objects.py",
)
FILES = (
    *previous.FILES,
    ".env.example",
    "requirements.txt",
    "requirements-p5-test.txt",
    "deploy/bk024-p5/p5_moto_settings.py",
    "deploy/bk024-p5/verify.py",
    "deploy/postgres/test.sh",
    "deploy/postgres/p2/verify.sh",
)


def historical_v3_sources():
    sources = historical.git_sources(BK024_V3_BASELINE)
    for path in previous.FILES:
        sources[path] = historical.git("show", f"{BK024_V3_BASELINE}:{path}")
    manifest_path = previous.MANIFEST.relative_to(historical.ROOT).as_posix()
    previous.read_contract(
        historical.git("show", f"{BK024_V3_BASELINE}:{manifest_path}")
    )
    return sources


def working_sources():
    sources = previous.working_sources()
    for path in FILES:
        file = historical.ROOT / path
        if file.is_file():
            sources[path] = file.read_bytes().replace(b"\r\n", b"\n")
    return sources


def inventory(sources):
    python_sources = discovery.closure(sources, roots=ROOTS)
    return python_sources | set(FILES), bk024_dynamic_v3.inventory(
        sources, python_sources
    )


def read_contract():
    raw = MANIFEST.read_bytes().replace(b"\r\n", b"\n")
    assert historical.sha(raw) == CONTRACT_SHA256, "BK-024/4 contract digest mismatch"
    contract = json.loads(raw)
    assert contract["version"] == VERSION and contract["kind"] == KIND
    assert tuple(contract["roots"]) == ROOTS, "BK-024/4 roots changed"
    assert tuple(contract["explicit_files"]) == FILES, "BK-024/4 explicit files changed"
    return contract


def guard_sources(sources, *, version=VERSION):
    assert version == VERSION, "unknown BK-024/4 capture contract"
    contract = read_contract()
    for path, digest in contract["files"].items():
        assert path in sources, "missing BK-024/4 protected file: " + path
        assert historical.sha(sources[path]) == digest, (
            "BK-024/4 protected blob changed: " + path
        )
    paths, references = inventory(sources)
    assert paths == set(contract["files"]), "BK-024/4 dependency inventory changed"
    assert references == contract["dynamic_references"], (
        "BK-024/4 dynamic reference inventory changed"
    )
    return {"version": VERSION, "sha256": CONTRACT_SHA256, "kind": KIND}
