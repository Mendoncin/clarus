"""D-14 static capture contract; never runtime identity or producer admission.

The BK-020 inventory remains frozen in ef06_support. This independent version
uses its dependency discovery without changing any historical pins or gates.
Validation reads a fixed manifest; it never generates or repairs one.
"""

import hashlib
import json
from pathlib import Path

from . import ef06_support as historical

VERSION = "clarus.capture-source/bk-021/1"
CONTRACT_SHA256 = "0617a5177431b13f0891c05b36276b6eda9b05d199928fdac7569b022408d1fb"
MANIFEST = Path(__file__).with_name("fixtures") / "bk021_capture_v1.json"


def read_contract(data=None):
    data = MANIFEST.read_bytes() if data is None else data
    # Checkout CRLF is not a source change, as in the historical current-tree guard.
    data = data.replace(b"\r\n", b"\n")
    assert hashlib.sha256(data).hexdigest() == CONTRACT_SHA256, (
        "BK-021 contract digest mismatch"
    )
    contract = json.loads(data)
    assert contract["version"] == VERSION, "unknown capture contract version"
    assert contract["kind"] == "static-source-inventory"
    assert tuple(contract["roots"]) == historical.ROOTS
    return contract


def guard_sources(sources, *, version=VERSION):
    assert version == VERSION, "unknown capture contract version"
    contract = read_contract()
    for path, expected in contract["files"].items():
        assert path in sources, "missing BK-021 protected file: " + path
        assert historical.sha(sources[path]) == expected, (
            "BK-021 protected blob changed: " + path
        )
    assert historical.closure(sources) == set(contract["files"]), (
        "BK-021 dependency inventory changed"
    )
    return {"version": VERSION, "sha256": CONTRACT_SHA256, "kind": contract["kind"]}
