"""Current BK-023 source inventory; BK-020/021/022 pins remain immutable.

This is not admission of a producer commit or final independent approval.
"""

import hashlib
import json
from pathlib import Path

from . import bk022_capture_contract as previous
from . import ef06_support as historical

VERSION = "clarus.capture-source/bk-023/1"
CONTRACT_SHA256 = "1fdc96e539ef051cead6065fd074bcfb3a26e0fd6fbbeea5cbc73676eedfa45f"
MANIFEST = Path(__file__).with_name("fixtures") / "bk023_capture_v1.json"
ROOTS = previous.ROOTS


def read_contract(data=None):
    raw = MANIFEST.read_bytes() if data is None else data
    raw = raw.replace(b"\r\n", b"\n")
    assert hashlib.sha256(raw).hexdigest() == CONTRACT_SHA256, (
        "BK-023 contract digest mismatch"
    )
    contract = json.loads(raw)
    assert contract["version"] == VERSION and tuple(contract["roots"]) == ROOTS
    return contract


def guard_sources(sources, *, version=VERSION):
    assert version == VERSION, "unknown BK-023 capture contract"
    contract = read_contract()
    for path, digest in contract["files"].items():
        assert path in sources, "missing BK-023 protected file: " + path
        assert historical.sha(sources[path]) == digest, (
            "BK-023 protected blob changed: " + path
        )
    assert previous.closure(sources) == set(contract["files"]), (
        "BK-023 dependency inventory changed"
    )
    return {"version": VERSION, "sha256": CONTRACT_SHA256, "kind": contract["kind"]}
