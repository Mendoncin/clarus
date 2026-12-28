import pytest

from . import bk024_capture_v2_contract as previous
from . import bk024_capture_v3_contract as current
from . import bk024_capture_v4_contract as successor
from . import ef06_support as historical

SETTINGS = "backend/config/settings/base.py"
URLCONF = "backend/config/urls.py"
NEW_MODULE = "backend/config/unpinned.py"
MODULE = b"def Target(*args): pass\n"


@pytest.fixture(scope="module")
def sources():
    return successor.historical_v3_sources()


def test_candidate_and_frozen_v2_validate_independently(sources):
    baseline = current.BK024_V2_BASELINE
    assert baseline == "8845d4faa08db77a64280ed2dbd7dba5efa1be69"
    assert historical.git("merge-base", "--is-ancestor", baseline, "HEAD") == b""
    assert previous.guard_sources(current.historical_v2_sources())["sha256"] == (
        "8353d7a1cda4c0a55a8885495de30edcd6f6be6d2747919d4f057f6ce52f1e97"
    )
    assert (
        previous.read_contract()["files"].keys()
        <= current.read_contract()["files"].keys()
    )
    assert current.guard_sources(sources)["version"] == current.VERSION
    with pytest.raises(AssertionError, match="BK-024/2 protected blob changed"):
        previous.guard_sources(sources)


@pytest.mark.parametrize(
    "path",
    [
        "backend/apps/documents/models.py",
        "backend/apps/documents/processing.py",
        "backend/apps/documents/recovery.py",
        "backend/apps/documents/tasks.py",
        "backend/apps/documents/views.py",
        "backend/apps/documents/migrations/0008_document_recovery_exhaustion.py",
        "deploy/bk024-p4/probes.py",
    ],
)
def test_remediation_and_operational_probe_are_protected(sources, path):
    assert path in current.read_contract()["files"]
    with pytest.raises(AssertionError, match="BK-024/3 protected blob changed") as exc:
        current.guard_sources(
            sources | {path: sources[path] + b"\n# source mutation\n"}
        )
    assert path in str(exc.value)


@pytest.mark.parametrize(
    "path,addition,module",
    [
        (
            URLCONF,
            b'from django import urls as u\nurlpatterns += [path("alt/", u.include("config.unpinned"))]',
            NEW_MODULE,
        ),
        (
            URLCONF,
            b'route_include = include\nurlpatterns += [path("alt/", route_include(("config.unpinned", "alt")))]',
            NEW_MODULE,
        ),
        (
            URLCONF,
            b'from django.conf.urls import include as inc2\nurlpatterns += [path("alt/", inc2(("config.unpinned", "probe")))]',
            NEW_MODULE,
        ),
        (
            URLCONF,
            b'from django.urls.conf import include as inc3\nurlpatterns += [path("alt/", inc3(("config.unpinned", "probe")))]',
            NEW_MODULE,
        ),
        (URLCONF, b'handler404 = "config.unpinned.Target"', NEW_MODULE),
        (SETTINGS, b'SESSION_ENGINE = "config.unpinned"', NEW_MODULE),
        (SETTINGS, b'DATABASE_ROUTERS = ["config.unpinned.Target"]', NEW_MODULE),
        (SETTINGS, b'PASSWORD_HASHERS = ["config.unpinned.Target"]', NEW_MODULE),
        (SETTINGS, b'EMAIL_BACKEND = "config.unpinned.Target"', NEW_MODULE),
        (
            SETTINGS,
            b'DEFAULT_EXCEPTION_REPORTER_FILTER = "config.unpinned.Target"',
            NEW_MODULE,
        ),
        (
            URLCONF,
            b'import importlib\nloader = getattr(importlib, "import_module")\nloader(".unpinned", "config")',
            NEW_MODULE,
        ),
        (
            SETTINGS,
            b'REST_FRAMEWORK.update(DEFAULT_PAGINATION_CLASS="config.unpinned.Target")',
            NEW_MODULE,
        ),
        (
            URLCONF,
            b'from django.utils.module_loading import autodiscover_modules as discover\ndiscover("unpinned")',
            "backend/apps/accounts/unpinned.py",
        ),
        (URLCONF, b'dynamic_registry.register("config.unpinned:Target")', NEW_MODULE),
    ],
)
def test_dynamic_dependency_detected_even_after_caller_is_rehashed(
    sources, monkeypatch, path, addition, module
):
    contract = current.read_contract()
    replacement = sources[path] + b"\n" + addition + b"\n"
    contract["files"][path] = historical.sha(replacement)
    monkeypatch.setattr(current, "read_contract", lambda: contract)
    changed = sources | {path: replacement, module: MODULE}
    with pytest.raises(AssertionError, match="unprotected dynamic dependency") as error:
        current.guard_sources(changed)
    assert module in str(error.value)


@pytest.mark.parametrize(
    "addition",
    [
        b'REST_FRAMEWORK.update({"DEFAULT_PAGINATION_CLASS": "config.pagination.StandardPagination"})',
        b'handler404 = "config.urls.handler403"',
    ],
)
def test_added_binding_to_existing_inventory_still_changes_contract(
    sources, monkeypatch, addition
):
    path = SETTINGS if addition.startswith(b"REST_FRAMEWORK") else URLCONF
    contract = current.read_contract()
    original = sources[path]
    if path == URLCONF:
        original += b"\ndef handler403(request, exception): pass\n"
    replacement = original + b"\n" + addition + b"\n"
    contract["files"][path] = historical.sha(replacement)
    monkeypatch.setattr(current, "read_contract", lambda: contract)
    with pytest.raises(AssertionError, match="dynamic reference inventory changed"):
        current.guard_sources(sources | {path: replacement})
