"""CI/read-only standard-library verification; works without Django or services."""

from . import bk021_capture_contract as bk021
from . import bk022_capture_contract as bk022
from . import ef06_support as bk020


def main():
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--current", choices=["bk022", "bk023"], default="bk022")
    args = parser.parse_args()
    for producer in bk020.PRODUCERS:
        bk020.guard_sources(bk020.git_sources(producer))
    bk021.guard_sources(bk020.git_sources("b913b03e4a043fdc5865bd44da98366860f031ec"))
    # Independently verify the immutable reviewed BK-022 commit even when the
    # caller explicitly selects its authorized successor for the working tree.
    bk022.guard_sources(bk020.git_sources("2faf52f7c5e191f698fbf53442287574b2cb9055"))
    sources = {
        path.relative_to(bk020.ROOT).as_posix(): path.read_bytes().replace(
            b"\r\n", b"\n"
        )
        for path in (bk020.ROOT / "backend").rglob("*.py")
    }
    if args.current == "bk023":
        from . import bk023_capture_contract

        print(bk023_capture_contract.guard_sources(sources))
    else:
        print(bk022.guard_sources(sources))


if __name__ == "__main__":
    main()
