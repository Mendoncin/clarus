"""D-14: both source contracts fail closed; no new producer is admitted."""

import copy

import pytest
from apps.documents.evaluation import reevaluation

from . import bk021_capture_contract as current
from . import ef06_support as historical

PINNED_FILES = tuple(current.read_contract()["files"])


@pytest.fixture(scope="module")
def sources():
    return {
        p.relative_to(historical.ROOT).as_posix(): p.read_bytes().replace(
            b"\r\n", b"\n"
        )
        for p in (historical.ROOT / "backend").rglob("*.py")
    }


def test_current_contract_and_historical_registry(sources):
    assert current.guard_sources(sources)["version"] == current.VERSION
    assert len(PINNED_FILES) == 43
    assert set(reevaluation.PRODUCERS) == set(historical.PRODUCERS)
    assert len(historical.PINNED) == 40
    # The changed implementation is never claimed to have historical identity.
    with pytest.raises(AssertionError, match="protected blob changed"):
        historical.guard_sources(sources)


@pytest.mark.parametrize("path", PINNED_FILES)
def test_current_protected_change_is_detected(sources, path):
    damaged = dict(sources)
    damaged[path] += b"\n# unexpected source alteration\n"
    with pytest.raises(AssertionError, match="BK-021 protected blob changed"):
        current.guard_sources(damaged)


@pytest.mark.parametrize("path", PINNED_FILES)
def test_current_missing_file_is_detected(sources, path):
    damaged = dict(sources)
    del damaged[path]
    with pytest.raises(AssertionError, match="missing BK-021 protected file"):
        current.guard_sources(damaged)


@pytest.mark.parametrize(
    "version", ["", "bk-020", "clarus.capture-source/bk-021/2", None]
)
def test_unknown_version_is_rejected(sources, version):
    with pytest.raises(AssertionError, match="unknown capture contract version"):
        current.guard_sources(sources, version=version)


def test_manifest_cannot_reseal_itself():
    raw = current.MANIFEST.read_bytes()
    with pytest.raises(AssertionError, match="contract digest mismatch"):
        current.read_contract(raw + b" ")
    assert current.read_contract(raw)["version"] == current.VERSION


def test_transitive_dependency_cannot_be_omitted(sources, monkeypatch):
    damaged = dict(sources)
    importer = "backend/apps/documents/indexing.py"
    dependency = "backend/apps/documents/unreviewed_capture_dependency.py"
    damaged[dependency] = b"LIMIT = 7\n"
    damaged[importer] += b"\nfrom .unreviewed_capture_dependency import LIMIT\n"
    with pytest.raises(AssertionError, match="protected blob changed"):
        current.guard_sources(damaged)
    # Reach completeness independently, even if an importer digest were reviewed
    # without also reviewing its new edge. This changes only the in-memory fake.
    contract = copy.deepcopy(current.read_contract())
    contract["files"][importer] = historical.sha(damaged[importer])
    monkeypatch.setattr(current, "read_contract", lambda: contract)
    with pytest.raises(AssertionError, match="dependency inventory changed"):
        current.guard_sources(damaged)
