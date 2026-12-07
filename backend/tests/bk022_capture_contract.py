"""D-16 BK-022 working-source inventory. Never runtime producer admission.

A passing working-tree check is not an attestation of a reviewed final commit.
BK-020 PRODUCERS and the immutable BK-021 manifest retain their own identities.
"""

import ast
import hashlib
import json
from pathlib import Path

from . import ef06_support as historical

VERSION = "clarus.capture-source/bk-022/1"
CONTRACT_SHA256 = "9e688e7116c3348fc79ce380069017e0c133b2ad6a6d0b3dd5c7a31c921bb4b6"
MANIFEST = Path(__file__).with_name("fixtures") / "bk022_capture_v1.json"
ROOTS = (
    *historical.ROOTS,
    "backend/config/observability/apps.py",
    "backend/config/observability/exceptions.py",
    "backend/config/observability/formatting.py",
    "backend/config/observability/middleware.py",
    "backend/config/observability/celery_signals.py",
    "backend/apps/conversations/turns.py",
    "backend/apps/conversations/views.py",
    "backend/apps/accounts/permissions.py",
    "backend/apps/widget/authentication.py",
    "backend/apps/widget/throttling.py",
    "backend/apps/integrations/authentication.py",
    "backend/apps/documents/views.py",
    "backend/apps/documents/management/commands/index_documents.py",
    "backend/apps/documents/management/commands/operational_metrics.py",
    "backend/apps/web/views.py",
    "backend/config/admin_site.py",
    "backend/apps/accounts/views.py",
    "backend/apps/accounts/institution_views.py",
    "backend/apps/accounts/invitation_logging.py",
    "backend/apps/institutions/analytics.py",
)


def closure(sources, *, roots=ROOTS):
    pending, seen = set(roots), set()
    while pending:
        path = pending.pop()
        assert path in sources, "missing BK-022 source: " + path
        if path in seen:
            continue
        seen.add(path)
        parts = path.split("/")
        for index in range(2, len(parts)):
            parent = "/".join(parts[:index]) + "/__init__.py"
            if parent in sources:
                pending.add(parent)
        tree = ast.parse(sources[path])
        package = path.removeprefix("backend/").split("/")[:-1]
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = required = [entry.name for entry in node.names]
            elif isinstance(node, ast.ImportFrom):
                base = (
                    ".".join(package[: len(package) - node.level + 1])
                    if node.level
                    else ""
                )
                base = ".".join(filter(None, (base, node.module)))
                names = [base, *(base + "." + entry.name for entry in node.names)]
                required = [base]
            else:
                continue
            for name in names:
                if name.split(".")[0] not in {"apps", "config"}:
                    continue
                resolved = historical.module_path(name, sources)
                if name in required:
                    assert resolved is not None, "unresolved BK-022 dependency: " + name
                if resolved:
                    pending.add(resolved)
    return seen


def read_contract(data=None):
    raw = MANIFEST.read_bytes() if data is None else data
    raw = raw.replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == CONTRACT_SHA256, (
        "BK-022 contract digest mismatch"
    )
    contract = json.loads(raw)
    assert contract["version"] == VERSION, "unknown BK-022 capture contract"
    assert contract["kind"] == "static-source-inventory"
    assert tuple(contract["roots"]) == ROOTS, "BK-022 roots changed"
    return contract


def guard_sources(sources, *, version=VERSION):
    assert version == VERSION, "unknown BK-022 capture contract"
    contract = read_contract()
    for path, digest in contract["files"].items():
        assert path in sources, "missing BK-022 protected file: " + path
        assert historical.sha(sources[path]) == digest, (
            "BK-022 protected blob changed: " + path
        )
    assert closure(sources) == set(contract["files"]), (
        "BK-022 dependency inventory changed"
    )
    return {"version": VERSION, "sha256": CONTRACT_SHA256, "kind": contract["kind"]}
