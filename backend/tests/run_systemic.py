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
    parser.add_argument("--fail-fast", action="store_true")
    parser.add_argument(
        "--native-settings",
        action="store_true",
        help="historical configuration/SDK guard regressions on unchanged test settings",
    )
    args = parser.parse_args()
    if args.native_settings and not args.regression:
        parser.error("--native-settings requires --regression")
    from .systemic_provider import install
    from .systemic_support import cleanup_media, configure, preflight

    try:
        m = configure(args.manifest)
        configure_profile(args.regression)
        install(m)
        preflight()
        # A previous interrupted consumer must not poison a later serial run.
        # This is a read-only entry condition, never an automatic purge.
        import redis

        from .systemic_support import require

        with redis.Redis.from_url(
            os.environ["BK023_BROKER"], socket_timeout=5
        ) as client:
            require(
                client.hlen("unacked") == 0 and client.zcard("unacked_index") == 0,
                "broker reservations left by a previous run",
            )
        if args.native_settings:
            os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings.test"
            import django

            django.setup()
            from .systemic_guards import install_database_guards

            install_database_guards()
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

    class OwnedRegressionMedia:
        @pytest.fixture
        def tmp_path(self):
            # Historical tests inspect tmp_path as their media directory. Keep
            # that assertion meaningful without escaping the P1 owned root.
            from .systemic_guards import WORKERS
            from .systemic_support import require

            require(
                not any(w.poll() is None for w in WORKERS),
                "live worker before media cleanup",
            )
            cleanup_media()
            return Path(os.environ["MEDIA_ROOT"])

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
                    *(["-x"] if args.fail_fast else []),
                    *selected,
                ],
                plugins=[audit, *([OwnedRegressionMedia()] if args.regression else [])],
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
