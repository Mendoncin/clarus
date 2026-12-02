"""Minimal P1 runner. ENV failures exit 3, pytest retains its own exit code."""

import argparse
import os
import subprocess
import sys
from pathlib import Path


def configure_profile(regression):
    if regression:
        os.environ["BK023_EAGER"] = "1"
    else:
        os.environ.pop("BK023_EAGER", None)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", required=True)
    parser.add_argument(
        "--regression",
        action="store_true",
        help="existing eager tests on the same owned services",
    )
    parser.add_argument("tests", nargs="*")
    args = parser.parse_args()
    from .systemic_provider import install
    from .systemic_support import cleanup_media, configure, preflight

    try:
        m = configure(args.manifest)
        configure_profile(args.regression)
        install(m)
        preflight()
    except Exception as error:
        print(f"ENV: {error}", file=sys.stderr)
        return 3
    root = Path(__file__).resolve().parents[2]
    os.chdir(root)
    for command in (["git", "branch", "--show-current"], ["git", "rev-parse", "HEAD"]):
        print(subprocess.check_output(command, text=True).strip(), flush=True)
    # This runner only needs pytest-django. SDK imports anyio before pytest;
    # disabling unrelated plugin autoload avoids its assert-rewrite warning.
    os.environ["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    import pytest

    selected = args.tests or [
        "backend/tests/test_systemic_pipeline.py",
        "backend/tests/test_systemic_isolation.py",
        "backend/tests/test_systemic_integration.py",
    ]

    class NoSilentSkips:
        skipped = []

        def pytest_collectreport(self, report):
            if report.skipped:
                self.skipped.append(report.nodeid)

        def pytest_runtest_logreport(self, report):
            if report.skipped:
                self.skipped.append(report.nodeid)

    audit = NoSilentSkips()
    try:
        result = int(
            pytest.main(
                [
                    "-p",
                    "pytest_django.plugin",
                    "-o",
                    "addopts=",
                    "-v",
                    "--tb=short",
                    "-rP",
                    *selected,
                ],
                plugins=[audit],
            )
        )
    finally:
        try:
            cleanup_media()
        except Exception as error:
            print(f"ENV cleanup failed: {error}", file=sys.stderr)
            return 3
    if audit.skipped:
        print("ENV: unexpected skips", audit.skipped, file=sys.stderr)
        return 3
    return result


if __name__ == "__main__":
    raise SystemExit(main())
