import pytest

from . import bk022_capture_contract as old
from . import bk023_capture_contract as current
from . import ef06_support as historical


def working():
    return {
        p.relative_to(historical.ROOT).as_posix(): p.read_bytes().replace(
            b"\r\n", b"\n"
        )
        for p in (historical.ROOT / "backend").rglob("*.py")
    }


def test_bk023_successor_does_not_repin_bk022():
    sources = working()
    assert current.guard_sources(sources)["version"] == current.VERSION
    assert (
        old.guard_sources(
            historical.git_sources("2faf52f7c5e191f698fbf53442287574b2cb9055")
        )["version"]
        == old.VERSION
    )
    with pytest.raises(AssertionError, match="protected blob changed"):
        old.guard_sources(sources)
    sources["backend/config/observability/celery_signals.py"] += b"\n# mutation\n"
    with pytest.raises(AssertionError, match="protected blob changed"):
        current.guard_sources(sources)
    with pytest.raises(AssertionError, match="digest mismatch"):
        current.read_contract(current.MANIFEST.read_bytes() + b" ")
