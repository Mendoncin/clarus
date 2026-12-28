import pytest

from . import bk022_capture_contract as discovery
from . import bk023_capture_contract as previous
from . import bk024_capture_contract as current
from . import ef06_support as historical
from .bk024_capture_v2_contract import BK024_V1_BASELINE


@pytest.fixture(scope="module")
def sources():
    return historical.git_sources(BK024_V1_BASELINE)


def test_frozen_inventory_and_predecessor_baseline(sources):
    assert current.guard_sources(sources) == {
        "version": current.VERSION,
        "sha256": current.CONTRACT_SHA256,
        "kind": current.KIND,
    }
    assert (
        previous.guard_sources(historical.git_sources(current.BK023_BASELINE))[
            "version"
        ]
        == previous.VERSION
    )
    with pytest.raises(AssertionError, match="BK-023 protected blob changed"):
        previous.guard_sources(sources)
    assert set(previous.ROOTS) <= set(current.ROOTS)
    assert (
        previous.read_contract()["files"].keys()
        <= current.read_contract()["files"].keys()
    )


@pytest.mark.parametrize(
    "path",
    [
        "backend/config/celery.py",
        "backend/config/middleware.py",
        "backend/config/readiness.py",
    ],
)
def test_protected_blob_mutation_and_absence_are_rejected(sources, path):
    changed = dict(sources)
    changed[path] += b"\n# mutation\n"
    with pytest.raises(AssertionError, match=f"protected blob changed: {path}"):
        current.guard_sources(changed)
    del changed[path]
    with pytest.raises(AssertionError, match=f"missing BK-024 protected file: {path}"):
        current.guard_sources(changed)


def test_manifest_digest_version_and_line_endings(sources):
    raw = current.MANIFEST.read_bytes().replace(b"\r\n", b"\n")
    assert current.read_contract(raw.replace(b"\n", b"\r\n")) == current.read_contract(
        raw
    )
    with pytest.raises(AssertionError, match="digest mismatch"):
        current.read_contract(raw + b" ")
    with pytest.raises(AssertionError, match="unknown BK-024 capture contract"):
        current.guard_sources(sources, version=previous.VERSION)


def test_unpinned_import_is_rejected_even_with_the_importer_digest_updated(
    sources, monkeypatch
):
    importer = "backend/config/middleware.py"
    dependency = "backend/config/undeclared_bk024.py"
    changed = dict(sources)
    changed[importer] += b"\nfrom config.undeclared_bk024 import MARKER\n"
    changed[dependency] = b"MARKER = True\n"
    assert dependency in discovery.closure(changed, roots=current.ROOTS)
    with pytest.raises(AssertionError, match="protected blob changed"):
        current.guard_sources(changed)

    # Reach completeness independently using a synthetic manifest in memory.
    contract = current.read_contract()
    contract["files"][importer] = historical.sha(changed[importer])
    monkeypatch.setattr(current, "read_contract", lambda: contract)
    with pytest.raises(AssertionError, match="dependency inventory changed"):
        current.guard_sources(changed)
