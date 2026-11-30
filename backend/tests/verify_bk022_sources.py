"""CI/read-only standard-library verification; works without Django or services."""

from . import bk021_capture_contract as bk021
from . import bk022_capture_contract as bk022
from . import ef06_support as bk020


def main():
    for producer in bk020.PRODUCERS:
        bk020.guard_sources(bk020.git_sources(producer))
    bk021.guard_sources(bk020.git_sources("b913b03e4a043fdc5865bd44da98366860f031ec"))
    sources = {
        path.relative_to(bk020.ROOT).as_posix(): path.read_bytes().replace(
            b"\r\n", b"\n"
        )
        for path in (bk020.ROOT / "backend").rglob("*.py")
    }
    print(bk022.guard_sources(sources))


if __name__ == "__main__":
    main()
