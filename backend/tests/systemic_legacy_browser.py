"""Guarded launcher of unmodified historical browser fixture servers."""

import argparse
import os
import runpy
from pathlib import Path

from .systemic_provider import install
from .systemic_support import configure, preflight


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--kind", choices=["widget", "panel"], required=True)
    args = parser.parse_args()
    m = configure(args.manifest)
    install(m)
    preflight()
    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings.test"
    from .systemic_guards import install_database_guards

    install_database_guards()
    namespace = runpy.run_path(
        str(Path(__file__).with_name(args.kind + "_browser_server.py")),
        run_name="__bk023_legacy__",
    )
    # The original Widget module blanks this env key at module load. Its main
    # still forbids SDK construction; restore the synthetic preflight capability
    # before invoking that unchanged main, rather than weakening the guard.
    os.environ["OPENAI_API_KEY"] = "bk023-synthetic-only"
    namespace["main"]()


if __name__ == "__main__":
    main()
