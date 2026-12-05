"""R5 scope, real collection substitution and external deadline controls."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from .systemic_c01 import ADAPTED, ORIGINAL
from .systemic_r5 import ROOT, validate_scope, worker_command
from .systemic_support import EnvironmentRejected
from .systemic_watchdog import watched_run


class R5ScopeTests(unittest.TestCase):
    def test_r5_executor_carries_django_fixture_to_nested_pytest(self):
        from types import SimpleNamespace
        from unittest.mock import patch

        from .systemic_profiles import execute

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            public, private = root / "public", root / "private"
            public.mkdir()
            private.mkdir()
            test = root / "test_child.py"
            test.write_text(
                "def test_settings_fixture(settings):\n"
                " settings.SECRET_KEY='synthetic-child-plugin'\n"
                " assert settings.SECRET_KEY=='synthetic-child-plugin'\n"
            )
            ini = root / "pytest.ini"
            ini.write_text("[pytest]\n")
            output = private / "nested-executor"
            output.mkdir()
            command = [
                sys.executable,
                "-B",
                "-c",
                "from django.conf import settings;"
                "settings.configure(SECRET_KEY='synthetic',INSTALLED_APPS=[],DATABASES={});"
                "import pytest;from tests.systemic_evidence import PytestEvidence;"
                "raise SystemExit(pytest.main("
                + repr(
                    [
                        "-q",
                        "-c",
                        str(ini),
                        "--rootdir",
                        str(root),
                        "--noconftest",
                        "--junitxml=" + str(output / "pytest.xml"),
                        str(test),
                    ]
                )
                + ",plugins=[PytestEvidence("
                + repr(str(output / "pytest-results.json"))
                + ")]))",
            ]
            with patch.dict(
                os.environ,
                BK023_PROFILE="R5",
                DJANGO_SETTINGS_MODULE="config.settings.test",
            ):
                evidence = SimpleNamespace(
                    directory=public, private=private, data={"processes": []}
                )
                code = execute(
                    evidence,
                    "nested",
                    command,
                    pytest=True,
                    timeout=60,
                )
            result = evidence.data["processes"][0]
            self.assertEqual(
                code,
                0,
                (result, (private / "nested.log").read_text(encoding="utf-8")),
            )
            self.assertEqual(result["counts"]["passed"], 1)
            self.assertEqual(result["counts"]["errors"], 0)

    def test_f07_identity_cannot_be_enabled_by_other_profiles(self):
        for profile in ("R1", "R2", "R3", "R4", ""):
            with self.subTest(profile=profile), self.assertRaises(EnvironmentRejected):
                validate_scope({"profile": "r5-f07"}, {"BK023_PROFILE": profile})

    def test_worker_foreign_database_or_endpoint_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / "probe.json"
            config.write_text("{}")
            m = {"root": directory, "pg_port": 19901, "run": "a" * 32}
            env = {
                "DB_HOST": "127.0.0.1",
                "DB_PORT": "19901",
                "DB_NAME": "test_clarus_f07_bk023",
                "DB_USER": "bk023",
                "DB_PASSWORD": m["run"],
                "BK023_PROFILE": "R5",
                "BK023_MANIFEST": os.environ.get("BK023_MANIFEST", "unit-manifest"),
            }
            # Supply a private manifest location only for this unit control.
            from unittest.mock import patch

            with patch.dict(os.environ, BK023_MANIFEST=env["BK023_MANIFEST"]):
                command = [
                    sys.executable,
                    str(ROOT / "backend/tests/f07_rv1_worker.py"),
                    str(config),
                ]
                self.assertIn(
                    "tests.systemic_f07_bootstrap", worker_command(command, env, m)
                )
                for key, value in (
                    ("DB_HOST", "192.0.2.1"),
                    ("DB_PORT", "55432"),
                    ("DB_NAME", "test_shared"),
                ):
                    with self.subTest(key=key), self.assertRaises(EnvironmentRejected):
                        worker_command(command, {**env, key: value}, m)

    def test_real_pytest_collection_replaces_only_original_c01(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / "backend/tests"
            folder.mkdir(parents=True)
            (folder / "test_f07_remediation.py").write_text(
                "def test_C01_real_pg_dump_restore_keeps_authority_current():\n raise AssertionError('UNSAFE_ORIGINAL_EXECUTED')\n"
            )
            (folder / "test_unrelated.py").write_text(
                "def test_unrelated():\n assert True\n"
            )
            (folder / "test_systemic_c01.py").write_text(
                "import pytest\npytestmark=pytest.mark.integration\ndef test_C01_owned_dump_restore_keeps_authority_current():\n assert True\n"
            )
            ini = root / "pytest.ini"
            ini.write_text("[pytest]\nmarkers=integration: explicit integration\n")
            result = root / "result.json"
            script = (
                "import pytest;from tests.systemic_r5 import R5Boundary;from tests.systemic_evidence import PytestEvidence;raise SystemExit(pytest.main("
                + repr(
                    [
                        "-c",
                        str(ini),
                        "--rootdir",
                        str(root),
                        "--noconftest",
                        "-m",
                        "not integration",
                        str(folder),
                    ]
                )
                + ",plugins=[R5Boundary(True),PytestEvidence("
                + repr(str(result))
                + ")]))"
            )
            run = subprocess.run(
                [sys.executable, "-B", "-c", script],
                env=dict(os.environ, PYTEST_DISABLE_PLUGIN_AUTOLOAD="1"),
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            data = json.loads(result.read_text())
            self.assertNotIn(ORIGINAL, data["selected"])
            self.assertEqual(data["deselected"], [ORIGINAL])
            self.assertIn(ADAPTED, data["selected"])
            self.assertEqual(data["counts"]["passed"], 2)
            self.assertEqual(data["counts"]["failed"], 0)


class ExternalWatchdogTests(unittest.TestCase):
    def test_deadline_reaps_own_tree_and_preserves_unrelated_process(self):
        with tempfile.TemporaryDirectory() as directory:
            unrelated = subprocess.Popen(
                [sys._base_executable, "-c", "import time;time.sleep(30)"]
            )
            try:
                with (Path(directory) / "child.log").open("w") as output:
                    code, proof = watched_run(
                        [sys.executable, "-c", "import time;time.sleep(30)"],
                        cwd=directory,
                        env=dict(os.environ),
                        stdout=output,
                        timeout=0.2,
                    )
                self.assertEqual(code, 124)
                self.assertTrue(proof["timed_out"] and proof["owned_root_reaped"])
                self.assertIsNone(unrelated.poll())
            finally:
                if unrelated.poll() is None:
                    unrelated.kill()
                unrelated.wait(timeout=10)


class FixedGlobalInputTests(unittest.TestCase):
    def test_semantically_equal_crlf_input_fails_before_callback(self):
        from unittest.mock import Mock

        from apps.conversations import knowledge_gap_evaluation_text as policy

        from .systemic_r5 import verify_global_inputs

        relative = (
            "backend/apps/conversations/evaluation_unicode/confusables-15.1-pt.json"
        )
        # A synthetic copy of the pinned LF fixture makes this unit control
        # independent of checkout EOLs. Runtime validation never normalizes it.
        original = (ROOT / relative).read_bytes().replace(b"\r\n", b"\n")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / relative
            target.parent.mkdir(parents=True)
            target.write_bytes(original)
            self.assertEqual(
                verify_global_inputs(root)["sha256"], policy.MAPPING_DIGEST
            )
            corrupted = original.replace(b"\n", b"\r\n")
            self.assertEqual(json.loads(corrupted), json.loads(original))
            target.write_bytes(corrupted)
            callback = Mock()
            with self.assertRaisesRegex(
                EnvironmentRejected, "fixed Unicode input digest"
            ):
                verify_global_inputs(root)
                callback()
            callback.assert_not_called()


class LinuxPortabilityV3Tests(unittest.TestCase):
    def test_direct_pytest_cannot_claim_f07(self):
        from . import systemic_round as round_gate

        with tempfile.TemporaryDirectory() as directory:
            manifest = Path(directory) / "manifest.json"
            manifest.write_text('{"profile":"r5-f07"}')
            with self.assertRaises(EnvironmentRejected):
                round_gate.guard_direct_pytest({"BK023_MANIFEST": str(manifest)})

    def test_database_cleanup_requires_lease_before_preflight(self):
        from unittest.mock import patch

        from . import systemic_r5

        with (
            patch.object(
                systemic_r5,
                "cleanup_lease",
                side_effect=EnvironmentRejected("claim required"),
            ),
            patch.object(
                systemic_r5,
                "preflight",
            ) as preflight,
        ):
            with self.assertRaises(EnvironmentRejected):
                systemic_r5.cleanup_test_databases({}, claim=None)
            preflight.assert_not_called()
