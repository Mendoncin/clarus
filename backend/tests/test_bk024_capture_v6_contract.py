import pytest

from . import bk024_capture_v5_contract as previous
from . import bk024_capture_v6_contract as current
from . import ef06_support as historical
from . import verify_bk022_sources as verifier


@pytest.fixture(scope="module")
def sources():
    return verifier.historical_v6_sources()


def test_v6_and_frozen_v5_verify_their_own_trees(sources):
    assert (
        historical.git("merge-base", "--is-ancestor", current.BK024_V5_BASELINE, "HEAD")
        == b""
    )
    assert previous.guard_sources(current.historical_v5_sources())["sha256"] == (
        "e0fa69996b4d41bc2dfd1d16531acd06928b8bfac62775a8b9de8cafe372d06a"
    )
    assert current.guard_sources(sources)["version"] == current.VERSION


def test_v6_changes_only_the_reviewed_p7_sources():
    before, after = previous.read_contract(), current.read_contract()
    assert {key for key in after if after[key] != before[key]} == {"version", "files"}
    assert after["files"].keys() == before["files"].keys()
    assert {
        path
        for path, digest in after["files"].items()
        if digest != before["files"][path]
    } == {
        "backend/apps/documents/recovery.py",
        "backend/apps/widget/static/widget/widget.css",
    }


def test_frozen_v6_verifies_its_reviewed_commit():
    baseline = verifier.BK024_V6_BASELINE
    assert historical.git("merge-base", "--is-ancestor", baseline, "HEAD") == b""
    assert current.guard_sources(verifier.historical_v6_sources())["sha256"] == (
        "c9e37d5ac4696f5153dac7ea0a6501ed4158a7480c4c69f9d83af75fc37252e6"
    )


@pytest.mark.parametrize(
    "path",
    [
        "backend/apps/documents/s3_storage.py",
        "backend/apps/documents/recovery.py",
        "backend/apps/widget/static/widget/widget.css",
        "backend/apps/documents/source_storage.py",
        "backend/apps/documents/migrations/0009_private_document_objects.py",
        "backend/apps/documents/management/commands/cleanup_document_objects.py",
        "backend/config/settings/document_storage.py",
        "deploy/postgres/grants.sql",
        "requirements.lock",
        "backend/apps/documents/migrations/0010_source_recovery.py",
        "backend/apps/documents/management/commands/document_recovery_status.py",
        "deploy/demo/demo_settings.py",
        "backend/apps/documents/management/commands/verify_document_objects.py",
        "deploy/bk024-p4/reconcile_periodic.py",
        "deploy/demo/demo_backup.py",
        "deploy/demo/demo_release.py",
        "deploy/demo/lifecycle.py",
    ],
)
def test_protected_files_reject_mutation_and_deletion(sources, path):
    changed = sources | {path: sources[path] + b"\n# mutation"}
    with pytest.raises(AssertionError, match="protected blob changed") as error:
        current.guard_sources(changed)
    assert path in str(error.value)
    del changed[path]
    with pytest.raises(
        AssertionError, match="missing BK-024/6 protected file"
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


def test_candidate_rejects_digest_and_missing_dynamic_binding(monkeypatch, sources):
    contract = current.read_contract()
    with monkeypatch.context() as changed:
        changed.setattr(current, "CONTRACT_SHA256", "0" * 64)
        with pytest.raises(AssertionError, match="digest mismatch"):
            current.guard_sources(sources)
    contract["dynamic_references"].pop()
    monkeypatch.setattr(current, "read_contract", lambda: contract)
    with pytest.raises(AssertionError, match="dynamic reference inventory changed"):
        current.guard_sources(sources)
