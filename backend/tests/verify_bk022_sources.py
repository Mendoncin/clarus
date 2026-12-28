"""CI/read-only standard-library verification; works without Django or services."""

from . import bk021_capture_contract as bk021
from . import bk022_capture_contract as bk022
from . import bk023_capture_contract as bk023
from . import bk024_capture_contract as bk024
from . import bk024_capture_v2_contract as bk024_v2
from . import bk024_capture_v3_contract as bk024_v3
from . import bk024_capture_v4_contract as bk024_v4
from . import bk024_capture_v5_contract as bk024_v5
from . import bk024_capture_v6_contract as bk024_v6
from . import bk024_capture_v7_contract as bk024_v7
from . import ef06_support as bk020

# Reviewed commits that froze BK-024/6 and /7.
BK024_V6_BASELINE = "4f5a9e7e5641a7a8295b510fc6e6b584121f46e9"
BK024_V7_BASELINE = "0bffa13fad2cad029740c52ec6429694cb1b68f0"


def historical_v6_sources():
    sources = bk020.git_sources(BK024_V6_BASELINE)
    for path in bk024_v6.FILES:
        sources[path] = bk020.git("show", f"{BK024_V6_BASELINE}:{path}")
    manifest = bk024_v6.MANIFEST.relative_to(bk020.ROOT).as_posix()
    frozen = bk020.git("show", f"{BK024_V6_BASELINE}:{manifest}")
    assert bk020.sha(frozen.replace(b"\r\n", b"\n")) == bk024_v6.CONTRACT_SHA256, (
        "BK-024/6 frozen manifest changed"
    )
    return sources


def historical_v7_sources():
    sources = bk020.git_sources(BK024_V7_BASELINE)
    for path in bk024_v7.FILES:
        sources[path] = bk020.git("show", f"{BK024_V7_BASELINE}:{path}")
    manifest = bk024_v7.MANIFEST.relative_to(bk020.ROOT).as_posix()
    frozen = bk020.git("show", f"{BK024_V7_BASELINE}:{manifest}")
    assert bk020.sha(frozen.replace(b"\r\n", b"\n")) == bk024_v7.CONTRACT_SHA256, (
        "BK-024/7 frozen manifest changed"
    )
    return sources


def main():
    import argparse

    parser = argparse.ArgumentParser()
    contracts = {"bk022": bk022, "bk023": bk023, "bk024": bk024_v7}
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--current", choices=contracts, default="bk022")
    selection.add_argument("--historical-only", action="store_true")
    args = parser.parse_args()
    for producer in bk020.PRODUCERS:
        bk020.guard_sources(bk020.git_sources(producer))
    bk021.guard_sources(bk020.git_sources("b913b03e4a043fdc5865bd44da98366860f031ec"))
    # Independently verify the immutable reviewed BK-022 commit even when the
    # caller explicitly selects its authorized successor for the working tree.
    bk022.guard_sources(bk020.git_sources("2faf52f7c5e191f698fbf53442287574b2cb9055"))
    baseline = bk023.guard_sources(bk020.git_sources(bk024.BK023_BASELINE))
    bk024_baseline = bk024.guard_sources(bk020.git_sources(bk024_v2.BK024_V1_BASELINE))
    bk024_v2_baseline = bk024_v2.guard_sources(bk024_v3.historical_v2_sources())
    bk024_v3_baseline = bk024_v3.guard_sources(bk024_v4.historical_v3_sources())
    bk024_v4_baseline = bk024_v4.guard_sources(bk024_v5.historical_v4_sources())
    bk024_v5_baseline = bk024_v5.guard_sources(bk024_v6.historical_v5_sources())
    bk024_v6_baseline = bk024_v6.guard_sources(historical_v6_sources())
    bk024_v7_baseline = bk024_v7.guard_sources(historical_v7_sources())
    if args.historical_only:
        print(baseline)
        print(bk024_baseline)
        print(bk024_v2_baseline)
        print(bk024_v3_baseline)
        print(bk024_v4_baseline)
        print(bk024_v5_baseline)
        print(bk024_v6_baseline)
        print(bk024_v7_baseline)
        print("Current working tree was not verified (--historical-only).")
        return
    print(contracts[args.current].guard_sources(bk024_v6.working_sources()))


if __name__ == "__main__":
    main()
