"""BK-024 P3 candidate. Freeze this inventory at independent acceptance."""

import json
from pathlib import Path

from . import bk022_capture_contract as discovery
from . import bk024_capture_contract as previous
from . import bk024_dynamic_sources
from . import ef06_support as historical

VERSION = "clarus.capture-source/bk-024/2"
KIND = previous.KIND
CONTRACT_SHA256 = "8353d7a1cda4c0a55a8885495de30edcd6f6be6d2747919d4f057f6ce52f1e97"
MANIFEST = Path(__file__).with_name("fixtures") / "bk024_capture_v2.json"
BK024_V1_BASELINE = "31cf4222168a8f915c96e441c38ef769bcdfc7da"

# Dynamic Django and Celery roots absent from the static import walk.
ROOTS = (
    *previous.ROOTS,
    "backend/config/urls.py",
    "backend/apps/accounts/admin.py",
    "backend/apps/accounts/urls.py",
    "backend/apps/integrations/urls.py",
    "backend/apps/web/urls.py",
    "backend/apps/widget/urls.py",
    "backend/apps/accounts/apps.py",
    "backend/apps/assistants/admin.py",
    "backend/apps/assistants/apps.py",
    "backend/apps/assistants/urls.py",
    "backend/apps/conversations/apps.py",
    "backend/apps/conversations/urls.py",
    "backend/apps/documents/admin.py",
    "backend/apps/documents/apps.py",
    "backend/apps/documents/urls.py",
    "backend/apps/institutions/admin.py",
    "backend/apps/institutions/apps.py",
    "backend/apps/institutions/urls.py",
    "backend/apps/integrations/apps.py",
    "backend/apps/web/apps.py",
    "backend/apps/widget/apps.py",
    "backend/config/admin_apps.py",
    "backend/config/pagination.py",
    "backend/config/settings/development.py",
    "backend/config/tasks.py",
)
FILES = (
    "Dockerfile",
    "compose.yaml",
    "deploy/gunicorn.conf.py",
    "deploy/local_settings.py",
    "backend/apps/widget/static/widget/loader.js",
    "backend/apps/widget/static/widget/js/api.js",
    "backend/apps/widget/static/widget/js/controller.js",
    "backend/apps/widget/static/widget/js/main.js",
    "backend/apps/widget/static/widget/js/render.js",
    "backend/apps/widget/static/widget/js/state.js",
    "backend/apps/widget/static/widget/widget.css",
    "backend/apps/widget/templates/widget/frame.html",
)


def working_sources():
    sources = previous.working_sources()
    for path in FILES:
        file = historical.ROOT / path
        if file.is_file():
            sources[path] = file.read_bytes().replace(b"\r\n", b"\n")
    return sources


def read_contract(data=None):
    raw = MANIFEST.read_bytes() if data is None else data
    raw = raw.replace(b"\r\n", b"\n")
    assert historical.sha(raw) == CONTRACT_SHA256, "BK-024/2 contract digest mismatch"
    contract = json.loads(raw)
    assert contract["version"] == VERSION, "unknown BK-024/2 manifest version"
    assert contract["kind"] == KIND, "BK-024/2 contract kind changed"
    assert tuple(contract["roots"]) == ROOTS, "BK-024/2 roots changed"
    assert tuple(contract["explicit_files"]) == FILES, "BK-024/2 explicit files changed"
    return contract


def guard_sources(sources, *, version=VERSION):
    assert version == VERSION, "unknown BK-024/2 capture contract"
    contract = read_contract()
    for path, digest in contract["files"].items():
        assert path in sources, "missing BK-024/2 protected file: " + path
        assert historical.sha(sources[path]) == digest, (
            "BK-024/2 protected blob changed: " + path
        )
    python_sources = discovery.closure(sources, roots=ROOTS)
    assert python_sources | set(FILES) == set(contract["files"]), (
        "BK-024/2 dependency inventory changed"
    )
    assert (
        bk024_dynamic_sources.inventory(sources, python_sources)
        == contract["dynamic_references"]
    ), "BK-024/2 dynamic reference inventory changed"
    return {"version": VERSION, "sha256": CONTRACT_SHA256, "kind": KIND}
