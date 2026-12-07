import copy

import pytest

from . import bk021_capture_contract as old
from . import bk022_capture_contract as current
from . import ef06_support as historical


@pytest.fixture(scope="module")
def sources():
    # Preserve the original manifest's assertions against its reviewed producer;
    # the authorized BK-023 working tree has a separate, fixed inventory test.
    return historical.git_sources("2faf52f7c5e191f698fbf53442287574b2cb9055")


def test_J07_current_and_historical_separate(sources):
    assert current.guard_sources(sources)["version"] == current.VERSION
    approved = historical.git_sources("b913b03e4a043fdc5865bd44da98366860f031ec")
    assert old.guard_sources(approved)["version"] == old.VERSION
    with pytest.raises(AssertionError, match="BK-021 protected blob changed"):
        old.guard_sources(sources)
    from apps.documents.evaluation.reevaluation import PRODUCERS

    assert set(PRODUCERS) == set(historical.PRODUCERS)


@pytest.mark.parametrize("path", current.ROOTS)
def test_J07_missing_changed_sources(sources, path):
    damaged = dict(sources)
    damaged[path] += b"\n# mutation\n"
    with pytest.raises(AssertionError, match="protected blob changed"):
        current.guard_sources(damaged)
    del damaged[path]
    with pytest.raises(AssertionError, match="missing"):
        current.guard_sources(damaged)


def test_J07_digest_and_version(sources):
    with pytest.raises(AssertionError, match="digest mismatch"):
        current.read_contract(current.MANIFEST.read_bytes() + b" ")
    with pytest.raises(AssertionError, match="unknown"):
        current.guard_sources(sources, version=old.VERSION)


def test_J07_closure_even_after_importer_review(sources, monkeypatch):
    damaged = dict(sources)
    importer = "backend/apps/documents/indexing.py"
    dependency = "backend/apps/documents/undeclared_bk022.py"
    damaged[dependency] = b"LIMIT = 7\n"
    damaged[importer] += b"\nfrom .undeclared_bk022 import LIMIT\n"
    assert dependency in current.closure(damaged)
    with pytest.raises(AssertionError, match="blob changed"):
        current.guard_sources(damaged)
    contract = copy.deepcopy(current.read_contract())
    contract["files"][importer] = historical.sha(damaged[importer])
    # Synthetic manifest only, to independently reach the closure guard.
    monkeypatch.setattr(current, "read_contract", lambda: contract)
    with pytest.raises(AssertionError, match="dependency inventory changed"):
        current.guard_sources(damaged)
