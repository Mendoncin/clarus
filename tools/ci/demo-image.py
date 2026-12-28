"""Build the image from the same source capture used by the E2 lifecycle."""

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "deploy/demo"))
from demo_release import snapshot  # noqa: E402


def main():
    with tempfile.TemporaryDirectory(prefix="clarus-image-capture-") as directory:
        base = Path(directory).resolve()
        result = snapshot(ROOT, base, disposable=True)
        tree = base / result["content"] / "tree"
        try:
            subprocess.run(
                [
                    "docker",
                    "build",
                    "--build-arg",
                    f"VCS_REF=content-{result['content']}",
                    "-t",
                    "clarus:ci-capture",
                    str(tree),
                ],
                check=True,
            )
        finally:
            for path in tree.rglob("*"):
                if path.is_dir():
                    path.chmod(0o700)
            tree.chmod(0o700)


if __name__ == "__main__":
    main()
