import json

import pytest

from . import bk022_capture_contract as discovery
from . import bk024_capture_contract as previous
from . import bk024_capture_v2_contract as current
from . import bk024_capture_v3_contract as successor
from . import bk024_capture_v4_contract as frozen_v4
from . import bk024_capture_v5_contract as frozen_v5
from . import bk024_capture_v6_contract as frozen_v6
from . import bk024_capture_v7_contract as candidate
from . import ef06_support as historical
from . import verify_bk022_sources


@pytest.fixture(scope="module")
def sources():
    return successor.historical_v2_sources()


def test_frozen_v2_verifies_its_tree_and_preserves_predecessor(sources):
    assert previous.guard_sources(
        historical.git_sources(current.BK024_V1_BASELINE)
    ) == {
        "version": previous.VERSION,
        "sha256": previous.CONTRACT_SHA256,
        "kind": previous.KIND,
    }
    with pytest.raises(AssertionError, match="BK-024 protected blob changed"):
        previous.guard_sources(sources)
    assert current.guard_sources(sources) == {
        "version": current.VERSION,
        "sha256": current.CONTRACT_SHA256,
        "kind": current.KIND,
    }
    assert set(previous.ROOTS) <= set(current.ROOTS)
    assert (
        previous.read_contract()["files"].keys()
        <= current.read_contract()["files"].keys()
    )


@pytest.mark.parametrize(
    "path",
    [
        "backend/config/settings/production.py",
        "backend/config/settings/production_http.py",
        "backend/apps/widget/urls.py",
        "backend/apps/widget/static/widget/loader.js",
        "backend/apps/conversations/urls.py",
        "backend/apps/documents/urls.py",
        "backend/apps/institutions/urls.py",
        "backend/apps/assistants/urls.py",
        "backend/config/admin_apps.py",
        "backend/apps/documents/apps.py",
        "backend/config/pagination.py",
        "backend/config/tasks.py",
        "Dockerfile",
        "deploy/local_settings.py",
    ],
)
def test_changed_or_missing_protected_file(sources, path):
    changed = sources | {path: sources[path] + b"\n"}
    with pytest.raises(AssertionError, match="protected blob changed") as error:
        current.guard_sources(changed)
    assert path in str(error.value)
    del changed[path]
    with pytest.raises(
        AssertionError, match="missing BK-024/2 protected file"
    ) as error:
        current.guard_sources(changed)
    assert path in str(error.value)


def test_added_import_is_rejected_even_if_importer_digest_is_updated(
    sources, monkeypatch
):
    importer = "backend/config/settings/production_http.py"
    added = "backend/config/settings/new_dependency.py"
    changed = sources | {
        importer: sources[importer] + b"\nfrom .new_dependency import MARKER\n",
        added: b"MARKER = True\n",
    }
    assert added in discovery.closure(changed, roots=current.ROOTS)
    with pytest.raises(AssertionError, match="protected blob changed"):
        current.guard_sources(changed)
    contract = current.read_contract()
    contract["files"][importer] = historical.sha(changed[importer])
    monkeypatch.setattr(current, "read_contract", lambda: contract)
    with pytest.raises(AssertionError, match="dependency inventory changed"):
        current.guard_sources(changed)
    del changed[added]
    with pytest.raises(AssertionError, match="unresolved BK-022 dependency"):
        current.guard_sources(changed)


def _rehash(monkeypatch, sources, path, replacement):
    contract = current.read_contract()
    contract["files"][path] = historical.sha(replacement)
    monkeypatch.setattr(current, "read_contract", lambda: contract)
    return sources | {path: replacement}


def test_existing_route_cannot_be_omitted_from_the_static_inventory(
    sources, monkeypatch
):
    route = "backend/apps/conversations/urls.py"
    roots = tuple(path for path in current.ROOTS if path != route)
    contract = current.read_contract()
    drop = discovery.closure(sources, roots=current.ROOTS) - discovery.closure(
        sources, roots=roots
    )
    assert route in drop
    contract["roots"] = list(roots)
    for path in drop:
        del contract["files"][path]
    monkeypatch.setattr(current, "ROOTS", roots)
    monkeypatch.setattr(current, "read_contract", lambda: contract)
    with pytest.raises(
        AssertionError, match="unprotected dynamic dependency.*conversations/urls"
    ):
        current.guard_sources(sources)


@pytest.mark.parametrize(
    "path,before,after",
    [
        (
            "backend/config/urls.py",
            b'    path("api/", include("apps.conversations.urls")),\n',
            b"",
        ),
        (
            "backend/config/settings/base.py",
            b"config.admin_apps.SecurityAdminConfig",
            b"django.contrib.admin",
        ),
        (
            "backend/config/admin_apps.py",
            b"config.admin_site.SecurityAdminSite",
            b"django.contrib.admin.sites.AdminSite",
        ),
        (
            "backend/apps/documents/apps.py",
            b"from . import signals  # noqa: F401",
            b"pass",
        ),
        ("backend/config/observability/apps.py", b"        register()\n", b""),
    ],
)
def test_removed_runtime_binding_rejects_new_file_digest(
    sources, monkeypatch, path, before, after
):
    assert before in sources[path]
    changed = _rehash(
        monkeypatch, sources, path, sources[path].replace(before, after, 1)
    )
    with pytest.raises(AssertionError, match="dynamic reference inventory changed"):
        current.guard_sources(changed)


def test_admin_discovery_requires_admin_config(sources, monkeypatch):
    path = "backend/config/admin_apps.py"
    changed = _rehash(
        monkeypatch,
        sources,
        path,
        sources[path]
        .replace(b"import AdminConfig", b"import SimpleAdminConfig")
        .replace(b"(AdminConfig):", b"(SimpleAdminConfig):"),
    )
    with pytest.raises(AssertionError, match="expected Django Admin autodiscovery"):
        current.guard_sources(changed)


@pytest.mark.parametrize(
    "path,addition",
    [
        (
            "backend/config/urls.py",
            b'\nfrom django.urls import include as mount\nurlpatterns += [path("new/", mount("config.unpinned"))]\n',
        ),
        (
            "backend/config/settings/base.py",
            b'\nREST_FRAMEWORK["DEFAULT_PAGINATION_CLASS"] = "config.unpinned.Target"\n',
        ),
        (
            "backend/config/settings/production.py",
            b'\nfrom django.utils.module_loading import import_string as load\nload("config.unpinned.Target")\n',
        ),
        (
            "backend/config/celery.py",
            b'\nfrom importlib import import_module as load\nload(".unpinned", package="config")\n',
        ),
        (
            "backend/config/settings/base.py",
            b'\nCELERY_IMPORTS += ("config.unpinned",)\n',
        ),
    ],
)
def test_unprotected_dynamic_import_rejects_new_file_digest(
    sources, monkeypatch, path, addition
):
    changed = _rehash(monkeypatch, sources, path, sources[path] + addition)
    with pytest.raises(
        AssertionError, match="unresolved dynamic module.*config.unpinned"
    ):
        current.guard_sources(changed)
    changed["backend/config/unpinned.py"] = b"class Target:\n    pass\n"
    with pytest.raises(
        AssertionError, match="unprotected dynamic dependency.*config/unpinned.py"
    ):
        current.guard_sources(changed)


def test_dynamic_target_requires_an_existing_object(sources, monkeypatch):
    path = "backend/config/settings/base.py"
    changed = _rehash(
        monkeypatch,
        sources,
        path,
        sources[path].replace(
            b"config.pagination.StandardPagination", b"config.pagination.Missing"
        ),
    )
    with pytest.raises(
        AssertionError, match="unresolved dynamic object.*config.pagination.Missing"
    ):
        current.guard_sources(changed)


@pytest.mark.parametrize("module", ["admin", "tasks"])
def test_new_autodiscovered_module_is_rejected_without_any_changed_file(
    sources, module
):
    added = f"backend/apps/integrations/{module}.py"
    assert added not in sources
    with pytest.raises(
        AssertionError, match=f"unprotected dynamic dependency.*integrations/{module}"
    ):
        current.guard_sources(sources | {added: b"MARKER = True\n"})


def test_accounts_router_object_exception_requires_the_drf_router(sources, monkeypatch):
    path = "backend/apps/accounts/urls.py"
    replacement = sources[path].replace(
        b"router = SimpleRouter()",
        b"router = type('Holder', (), {'urls': 'config.unpinned'})()",
    )
    changed = _rehash(monkeypatch, sources, path, replacement)
    with pytest.raises(AssertionError, match="expected SimpleRouter URL objects"):
        current.guard_sources(changed)


def test_dynamic_checker_distinguishes_imports_from_ordinary_strings(
    sources, monkeypatch
):
    path = "backend/config/settings/base.py"
    changed = _rehash(
        monkeypatch, sources, path, sources[path] + b'\nNOTICE = "apps.not_an_import"\n'
    )
    assert current.guard_sources(changed)["version"] == current.VERSION


def test_digest_version_and_lf_are_guarded(sources, monkeypatch):
    raw = current.MANIFEST.read_bytes()
    assert b"\r" not in raw and raw.endswith(b"\n")
    assert current.read_contract(raw.replace(b"\n", b"\r\n")) == current.read_contract(
        raw
    )
    with pytest.raises(AssertionError, match="contract digest mismatch"):
        current.read_contract(raw + b" ")
    with pytest.raises(AssertionError, match="unknown BK-024/2 capture contract"):
        current.guard_sources(sources, version=previous.VERSION)

    wrong = current.read_contract()
    wrong["version"] = previous.VERSION
    mutated = json.dumps(wrong).encode()
    monkeypatch.setattr(current, "CONTRACT_SHA256", historical.sha(mutated))
    with pytest.raises(AssertionError, match="unknown BK-024/2 manifest version"):
        current.read_contract(mutated)


def test_source_verifier_distinguishes_historical_and_current(monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["verify", "--historical-only"])
    verify_bk022_sources.main()
    historical_output = capsys.readouterr().out
    assert previous.VERSION in historical_output
    assert current.VERSION in historical_output
    assert successor.VERSION in historical_output
    assert frozen_v4.VERSION in historical_output
    assert frozen_v5.VERSION in historical_output
    assert frozen_v6.VERSION in historical_output
    assert candidate.VERSION not in historical_output
    assert "Current working tree was not verified" in historical_output

    monkeypatch.setattr("sys.argv", ["verify", "--current", "bk024"])
    verify_bk022_sources.main()
    current_output = capsys.readouterr().out
    assert candidate.VERSION in current_output
    assert candidate.CONTRACT_SHA256 in current_output
