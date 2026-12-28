"""Pinned source inventory for the BK-024 working tree."""

import json
from pathlib import Path

from . import bk022_capture_contract as discovery
from . import bk023_capture_contract as previous
from . import ef06_support as historical

VERSION = "clarus.capture-source/bk-024/1"
KIND = "static-source-inventory"
CONTRACT_SHA256 = "6d0ba7c863da98121a27119b9c43157d6d5ab1d2a319e10693dcc307f11e1ec9"
MANIFEST = Path(__file__).with_name("fixtures") / "bk024_capture_v1.json"
BK023_BASELINE = "277d5f25851871bd61e9d2114970577a5dedc8d5"
# Django resolves middleware, entrypoints and management commands by name.
ROOTS = (
    *previous.ROOTS,
    "backend/config/asgi.py",
    "backend/config/middleware.py",
    "backend/config/observability/management/commands/readiness.py",
    "backend/config/settings/production.py",
    "backend/config/wsgi.py",
    "backend/manage.py",
)


def working_sources():
    return {
        path.relative_to(historical.ROOT).as_posix(): path.read_bytes().replace(
            b"\r\n", b"\n"
        )
        for path in (historical.ROOT / "backend").rglob("*.py")
    }


def read_contract(data=None):
    raw = MANIFEST.read_bytes() if data is None else data
    assert historical.sha(raw.replace(b"\r\n", b"\n")) == CONTRACT_SHA256, (
        "BK-024 contract digest mismatch"
    )
    contract = json.loads(raw)
    assert contract["version"] == VERSION and contract["kind"] == KIND
    assert tuple(contract["roots"]) == ROOTS, "BK-024 roots changed"
    return contract


def guard_sources(sources, *, version=VERSION):
    assert version == VERSION, "unknown BK-024 capture contract"
    contract = read_contract()
    for path, digest in contract["files"].items():
        assert path in sources, "missing BK-024 protected file: " + path
        assert historical.sha(sources[path]) == digest, (
            "BK-024 protected blob changed: " + path
        )
    assert discovery.closure(sources, roots=ROOTS) == set(contract["files"]), (
        "BK-024 dependency inventory changed"
    )
    return {"version": VERSION, "sha256": CONTRACT_SHA256, "kind": KIND}
