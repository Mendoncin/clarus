"""Candidate BK-024 P6-E4 source inventory and immutable P5 baseline."""

import json

from . import bk022_capture_contract as discovery
from . import bk024_capture_v4_contract as previous
from . import bk024_dynamic_v3
from . import ef06_support as historical

VERSION = "clarus.capture-source/bk-024/5"
KIND = previous.KIND
BK024_V4_BASELINE = "60e19b0dea1849b5cd376bbfda73da8c1d1330a4"
CONTRACT_SHA256 = "ab1db114c30e9fa699896cec318313ee286c19abaa56c9ace3af00343731ae73"
MANIFEST = previous.MANIFEST.with_name("bk024_capture_v5.json")
ROOTS = (
    *previous.ROOTS,
    "backend/apps/documents/management/commands/document_recovery_status.py",
    "backend/apps/documents/migrations/0010_source_recovery.py",
    "deploy/demo/demo_settings.py",
    "backend/apps/documents/management/commands/verify_document_objects.py",
)
FILES = (
    *previous.FILES,
    "compose.demo.yaml",
    "deploy/demo/lifecycle.py",
    "deploy/demo/demo_settings.py",
    "deploy/demo/demo_origins.py",
    "deploy/demo/demo_errors.py",
    "deploy/demo/synthetic_provider.py",
    "deploy/demo/volume_guard.py",
    "deploy/demo/volume_tool.py",
    "deploy/demo/demo_identity.py",
    "deploy/demo/demo_backup.py",
    "deploy/demo/demo_http.py",
    "deploy/demo/demo_wsgi.py",
    "deploy/demo/ingress.py",
    "deploy/demo/bootstrap.py",
    "deploy/demo/verify.py",
    "deploy/demo/host_page.py",
    "deploy/demo/demo.sh",
    "deploy/demo/calibration.json",
    ".dockerignore",
    "deploy/static_build.py",
    "deploy/demo/demo_release.py",
    "deploy/demo/browser_check.mjs",
    "deploy/demo/documents/empresa/beneficios.txt",
    "deploy/demo/documents/empresa/ferias.txt",
    "deploy/demo/documents/empresa/politicas.txt",
    "deploy/demo/documents/universidade/calendario.txt",
    "deploy/demo/documents/universidade/matricula.txt",
    "deploy/demo/documents/universidade/regulamento.txt",
    "deploy/demo/documents/upload/empresa-estacionamento.txt",
    "deploy/demo/documents/upload/universidade-biblioteca.txt",
    "deploy/postgres/bootstrap.sh",
    "deploy/postgres/bootstrap.sql",
    "deploy/postgres/defaults.sql",
    "deploy/postgres/initdb/10-clarus.sh",
)


def historical_v4_sources():
    sources = historical.git_sources(BK024_V4_BASELINE)
    for path in previous.FILES:
        sources[path] = historical.git("show", f"{BK024_V4_BASELINE}:{path}")
    manifest_path = previous.MANIFEST.relative_to(historical.ROOT).as_posix()
    previous.read_contract()
    assert (
        historical.sha(
            historical.git("show", f"{BK024_V4_BASELINE}:{manifest_path}").replace(
                b"\r\n", b"\n"
            )
        )
        == previous.CONTRACT_SHA256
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
    assert historical.sha(raw) == CONTRACT_SHA256, "BK-024/5 contract digest mismatch"
    contract = json.loads(raw)
    assert contract["version"] == VERSION and contract["kind"] == KIND
    assert tuple(contract["roots"]) == ROOTS, "BK-024/5 roots changed"
    assert tuple(contract["explicit_files"]) == FILES, "BK-024/5 explicit files changed"
    return contract


def guard_sources(sources, *, version=VERSION):
    assert version == VERSION, "unknown BK-024/5 capture contract"
    contract = read_contract()
    for path, digest in contract["files"].items():
        assert path in sources, "missing BK-024/5 protected file: " + path
        assert historical.sha(sources[path]) == digest, (
            "BK-024/5 protected blob changed: " + path
        )
    paths, references = inventory(sources)
    assert paths == set(contract["files"]), "BK-024/5 dependency inventory changed"
    assert references == contract["dynamic_references"], (
        "BK-024/5 dynamic reference inventory changed"
    )
    return {"version": VERSION, "sha256": CONTRACT_SHA256, "kind": KIND}
