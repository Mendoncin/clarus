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
    if "--profile" in sys.argv:
        from .systemic_profiles import main as profile_main

        return profile_main()
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", required=True)
    parser.add_argument(
        "--regression",
        action="store_true",
        help="existing eager tests on the same owned services",
    )
    parser.add_argument("tests", nargs="*")
    parser.add_argument("--fail-fast", action="store_true")
    parser.add_argument("--evidence-dir")
    parser.add_argument("--reverse", action="store_true")
    parser.add_argument("--collect-only", action="store_true")
    parser.add_argument("--allow-historical-skips", action="store_true")
    parser.add_argument("--r5-adapter", action="store_true")
    parser.add_argument("--r5-global", action="store_true")
    parser.add_argument("--r5-cleanup-claim")
    parser.add_argument(
        "--default-marker",
        action="store_true",
        help="preserve the global suite's not-integration default",
    )
    parser.add_argument(
        "--native-settings",
        action="store_true",
        help="historical configuration/SDK guard regressions on unchanged test settings",
    )
    args = parser.parse_args()
    if args.native_settings and not args.regression:
        parser.error("--native-settings requires --regression")
    import json

    if args.r5_cleanup_claim is not None:
        from .systemic_r5 import cleanup_test_databases

        if args.tests or args.r5_global or args.r5_adapter:
            parser.error("cleanup does not execute tests")
        try:
            os.environ["BK023_PROFILE"] = "R5"
            manifest = json.loads(Path(args.manifest).read_bytes())
            result = cleanup_test_databases(
                manifest, claim=args.r5_cleanup_claim, manifest_path=args.manifest
            )
            print(json.dumps(result), flush=True)
            return 0
        except Exception as error:
            print(f"ENV: R5 cleanup refused ({type(error).__name__})", file=sys.stderr)
            return 3
    if (
        not args.r5_global
        and json.loads(Path(args.manifest).read_bytes()).get("profile") == "r5-f07"
    ):
        from .systemic_round import f07_focal_lease

        try:
            with f07_focal_lease(os.environ):
                return _execute(args, parser, f07_lease=True)
        except (OSError, RuntimeError, ValueError, KeyError):
            print("ENV: F07 focal lease refused", file=sys.stderr)
            return 3
    return _execute(args, parser)


def _execute(args, parser, *, f07_lease=False):
    from .systemic_provider import install
    from .systemic_support import cleanup_media, configure, preflight

    root = Path(__file__).resolve().parents[2]
    observer = None
    try:
        m = configure(args.manifest)
        from .systemic_support import require

        require(
            m.get("profile") not in {"pg-only", "ci-pg", "r5-f07"}
            or args.regression
            and args.native_settings,
            "PostgreSQL-only resources require native historical settings",
        )
        if m.get("profile") == "r5-f07":
            from .systemic_round import (
                B2_SELECTORS,
                open_ef02_observer,
                validate_current_round,
            )

            require(
                args.r5_adapter and args.default_marker and args.evidence_dir,
                "R5 mandatory adapter/evidence/default selection",
            )
            if args.r5_global:
                require(
                    args.tests == ["backend/tests"]
                    and args.allow_historical_skips
                    and not (args.fail_fast or args.reverse),
                    "R5 exact global selection",
                )
                validate_current_round(
                    root,
                    m,
                    os.environ,
                    claim_id=os.environ.get("BK023_R5_CLAIM"),
                    phase="collect" if args.collect_only else "execute",
                )
                if not args.collect_only:
                    observer = open_ef02_observer(os.environ)
            else:
                require(
                    f07_lease
                    and len(args.tests) == len(B2_SELECTORS)
                    and set(args.tests) == B2_SELECTORS
                    and not (args.collect_only or args.reverse or args.fail_fast),
                    "F07 limited to B2 focal selection",
                )
        configure_profile(args.regression)
        install(m)
        preflight()
        if m.get("profile") != "r5-f07":
            require(
                not args.r5_adapter and not args.r5_global,
                "R5 flags require exclusive R5 resources",
            )
        # A previous interrupted consumer must not poison a later serial run.
        # This is a read-only entry condition, never an automatic purge.
        import redis

        from .systemic_support import require

        if m.get("profile") not in {"pg-only", "ci-pg", "r5-f07"}:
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
        if observer is not None:
            observer.pytest_unconfigure()
        print(f"ENV: {error}", file=sys.stderr)
        return 3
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
    evidence_plugins, evidence_options = [], []
    if args.r5_adapter:
        from .systemic_r5 import R5Boundary

        evidence_plugins.append(R5Boundary(args.r5_global, args.evidence_dir))
    if args.evidence_dir:
        from .systemic_evidence import PytestEvidence

        directory = Path(args.evidence_dir).resolve()
        directory.mkdir(parents=True, exist_ok=True)
        evidence_plugins.append(
            PytestEvidence(directory / "pytest-results.json", args.reverse)
        )
        evidence_options = ["--junitxml=" + str(directory / "pytest.xml")]
    elif args.reverse:
        parser.error("--reverse requires --evidence-dir (actual order evidence)")
    from contextlib import nullcontext

    from .systemic_round import mark_pytest_runner

    try:
        with mark_pytest_runner() if m.get("profile") == "r5-f07" else nullcontext():
            result = int(
                pytest.main(
                    [
                        "-p",
                        "pytest_django.plugin",
                        "--rootdir",
                        str(root),
                        "-o",
                        "addopts=",
                        "-v",
                        "--tb=short",
                        "-rP",
                        *evidence_options,
                        *(["--collect-only"] if args.collect_only else []),
                        *(["-m", "not integration"] if args.default_marker else []),
                        *(
                            ["--basetemp", str(Path(m["root"]) / "pytest-tmp")]
                            if args.r5_adapter
                            else []
                        ),
                        *(["-x"] if args.fail_fast else []),
                        *selected,
                    ],
                    plugins=[
                        audit,
                        *([observer] if observer is not None else []),
                        *evidence_plugins,
                        *(
                            [OwnedRegressionMedia()]
                            if args.regression and not args.native_settings
                            else []
                        ),
                    ],
                )
            )
    finally:
        try:
            cleanup_media()
        except Exception as error:
            print(f"ENV cleanup failed: {error}", file=sys.stderr)
            return 3
    if observer is not None:
        from .systemic_round import observer_exit

        result = observer_exit(observer, result)
    if audit.skipped and not args.allow_historical_skips:
        print("ENV: unexpected skips", audit.skipped, file=sys.stderr)
        return 3
    return result


if __name__ == "__main__":
    raise SystemExit(main())
