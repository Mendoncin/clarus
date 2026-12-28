"""Candidate source inventory for BK-024 P4."""

import json

from . import bk022_capture_contract as discovery
from . import bk024_capture_v2_contract as previous
from . import bk024_dynamic_v3
from . import ef06_support as historical

VERSION = "clarus.capture-source/bk-024/3"
KIND = previous.KIND
BK024_V2_BASELINE = "8845d4faa08db77a64280ed2dbd7dba5efa1be69"
CONTRACT_SHA256 = "f1c9ab0da081468963bdaee466a429cf36d9f2239da6298899528c985950314d"
MANIFEST = previous.MANIFEST.with_name("bk024_capture_v3.json")
ROOTS = (
    *previous.ROOTS,
    "deploy/local_settings.py",
    "backend/apps/documents/management/commands/reconcile_jobs.py",
    "backend/apps/documents/migrations/0007_document_recovery.py",
    "backend/apps/documents/migrations/0008_document_recovery_exhaustion.py",
)
FILES = (
    *previous.FILES,
    "compose.bk024-p4.yaml",
    "deploy/bk024-p4/valkey.conf",
    "deploy/bk024-p4/measure.sh",
    "deploy/bk024-p4/prepare.py",
    "deploy/bk024-p4/probes.py",
    "deploy/bk024-p4/reconcile_periodic.py",
    "deploy/bk024-p4/recovery_loss.py",
    "deploy/bk024-p4/worker_supervisor.py",
    "deploy/postgres/grants.sql",
    "deploy/bk024-p4/workload_settings.py",
    "requirements.lock",
)


def historical_v2_sources():
    sources = historical.git_sources(BK024_V2_BASELINE)
    for path in previous.FILES:
        sources[path] = historical.git("show", f"{BK024_V2_BASELINE}:{path}")
    manifest_path = previous.MANIFEST.relative_to(historical.ROOT).as_posix()
    previous.read_contract(
        historical.git("show", f"{BK024_V2_BASELINE}:{manifest_path}")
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
    references = bk024_dynamic_v3.inventory(sources, python_sources)
    return python_sources | set(FILES), references


def read_contract(data=None):
    raw = MANIFEST.read_bytes() if data is None else data
    raw = raw.replace(b"\r\n", b"\n")
    assert historical.sha(raw) == CONTRACT_SHA256, "BK-024/3 contract digest mismatch"
    contract = json.loads(raw)
    assert contract["version"] == VERSION, "unknown BK-024/3 manifest version"
    assert contract["kind"] == KIND, "BK-024/3 contract kind changed"
    assert tuple(contract["roots"]) == ROOTS, "BK-024/3 roots changed"
    assert tuple(contract["explicit_files"]) == FILES, "BK-024/3 explicit files changed"
    return contract


def guard_sources(sources, *, version=VERSION):
    assert version == VERSION, "unknown BK-024/3 capture contract"
    contract = read_contract()
    for path, digest in contract["files"].items():
        assert path in sources, "missing BK-024/3 protected file: " + path
        assert historical.sha(sources[path]) == digest, (
            "BK-024/3 protected blob changed: " + path
        )
    paths, references = inventory(sources)
    assert paths == set(contract["files"]), "BK-024/3 dependency inventory changed"
    assert references == contract["dynamic_references"], (
        "BK-024/3 dynamic reference inventory changed"
    )
    return {"version": VERSION, "sha256": CONTRACT_SHA256, "kind": KIND}
