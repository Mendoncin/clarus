import pytest

from . import bk024_capture_v3_contract as previous
from . import bk024_capture_v4_contract as current
from . import bk024_capture_v5_contract as successor
from . import ef06_support as historical


@pytest.fixture(scope="module")
def sources():
    return successor.historical_v4_sources()


def test_v4_and_frozen_v3_verify_their_own_trees(sources):
    assert (
        historical.git("merge-base", "--is-ancestor", current.BK024_V3_BASELINE, "HEAD")
        == b""
    )
    assert previous.guard_sources(current.historical_v3_sources())["sha256"] == (
        "f1c9ab0da081468963bdaee466a429cf36d9f2239da6298899528c985950314d"
    )
    assert (
        previous.read_contract()["files"].keys()
        <= current.read_contract()["files"].keys()
    )
    assert current.guard_sources(sources)["version"] == current.VERSION


@pytest.mark.parametrize(
    "path",
    [
        "backend/apps/documents/s3_storage.py",
        "backend/apps/documents/source_storage.py",
        "backend/apps/documents/migrations/0009_private_document_objects.py",
        "backend/apps/documents/management/commands/cleanup_document_objects.py",
        "backend/config/settings/document_storage.py",
        "deploy/postgres/grants.sql",
        "requirements.lock",
    ],
)
def test_protected_files_reject_mutation_and_deletion(sources, path):
    changed = sources | {path: sources[path] + b"\n# mutation"}
    with pytest.raises(AssertionError, match="protected blob changed") as error:
        current.guard_sources(changed)
    assert path in str(error.value)
    del changed[path]
    with pytest.raises(
        AssertionError, match="missing BK-024/4 protected file"
    ) as error:
        current.guard_sources(changed)
    assert path in str(error.value)


@pytest.mark.parametrize(
    "root,code,diagnostic",
    [
        (
            "backend/config/settings/document_storage.py",
            b'STORAGES = {"test": {"BACKEND": "apps.documents.unpinned.Target"}}',
            "unprotected dynamic dependency",
        ),
        (
            "backend/config/urls.py",
            b'from django.urls.conf import include as alias\nurlpatterns += [path("x/", alias("apps.documents.unpinned"))]',
            "unprotected dynamic dependency",
        ),
        (
            "backend/apps/documents/s3_storage.py",
            b"from apps.documents import unpinned",
            "dependency inventory changed",
        ),
    ],
)
def test_new_imports_detected_even_with_caller_rehashed(
    sources, monkeypatch, root, code, diagnostic
):
    changed = sources[root] + b"\n" + code + b"\n"
    contract = current.read_contract()
    contract["files"][root] = historical.sha(changed)
    monkeypatch.setattr(current, "read_contract", lambda: contract)
    with pytest.raises(AssertionError, match=diagnostic):
        current.guard_sources(
            sources
            | {
                root: changed,
                "backend/apps/documents/unpinned.py": b"class Target: pass\n",
            }
        )
