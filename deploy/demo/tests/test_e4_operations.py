"""Unit tests of release capture, independent routines and alert thresholds."""

import importlib.util
import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import demo_release  # noqa: E402
from lifecycle import SERVICES, Demo, Failure  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location(
    "periodic", ROOT / "deploy/bk024-p4/reconcile_periodic.py"
)
periodic = importlib.util.module_from_spec(spec)
spec.loader.exec_module(periodic)


class E4OperationsTests(unittest.TestCase):
    def test_upgrade_plan_authenticates_phase_and_backup(self):
        demo = Demo.__new__(Demo)
        demo.values = {"DEMO_SECRET_KEY": "secret"}
        plan = {"phase": "prepared", "backup_mac": "original"}
        demo.sign_upgrade(plan)
        for key, replacement in (("phase", "deploying"), ("backup_mac", "different")):
            with self.subTest(key=key), self.assertRaisesRegex(Failure, "autenticação"):
                demo.verify_upgrade_plan(plan | {key: replacement})
        with self.assertRaisesRegex(Failure, "autenticação"):
            demo.verify_upgrade_plan({"phase": "prepared"})

    def test_upgrade_compares_all_durable_archives(self):
        archives = dict.fromkeys(
            ("broker", "cache", "media", "postgres", "state"), "old"
        )
        verify = Mock()
        guard = Mock()
        with patch(
            "demo_backup.stream", side_effect=["new", "old", "new", "old", "old"]
        ) as stream:
            self.assertEqual(
                Demo.upgrade_differences(None, guard, archives, verify),
                ["broker", "media"],
            )
        self.assertEqual(stream.call_count, 5)
        self.assertEqual(verify.call_count, 6)

    def test_stale_upgrade_cancel_requires_original_schema_and_consent(self):
        plan = {
            "phase": "prepared",
            "target": {"content": "target"},
            "schema": ["0009_private_document_objects"],
            "schema_hash": "original",
        }
        inventory = {"volume": {}}
        demo = Mock(
            project="test",
            disposable=True,
            identity={"upgrade": plan.copy()},
            running=dict.fromkeys(SERVICES),
        )
        demo.inventory.return_value = inventory
        demo.verify_prepared_upgrade.return_value = {"postgres": "archive"}
        demo.temporary_guard.return_value = nullcontext(Mock())
        demo.upgrade_differences.return_value = ["postgres"]
        demo.inspect_upgrade_source.return_value = ({}, plan["schema"], "changed")
        with (
            patch("sys.stdin", io.StringIO("wrong\n")),
            self.assertRaisesRegex(Failure, "recusado"),
        ):
            Demo.cancel_upgrade(demo, inventory)
        demo.inspect_upgrade_source.assert_not_called()
        with (
            patch("sys.stdin", io.StringIO("CANCEL-UPGRADE test target\n")),
            self.assertRaisesRegex(Failure, "Schema"),
        ):
            Demo.cancel_upgrade(demo, inventory)
        demo.save_identity.assert_not_called()
        self.assertEqual(demo.identity["upgrade"]["phase"], "prepared")
        demo.inspect_upgrade_source.return_value = (
            {},
            plan["schema"],
            plan["schema_hash"],
        )
        with patch("sys.stdin", io.StringIO("CANCEL-UPGRADE test target\n")):
            Demo.cancel_upgrade(demo, inventory)
        self.assertNotIn("upgrade", demo.identity)
        self.assertEqual(demo.identity["last_cancelled_upgrade"]["phase"], "cancelled")
        demo.save_identity.assert_called_once()

    def test_content_identity_and_checkout_independence(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "checkout"
            base = Path(temporary) / "versions"
            root.mkdir()
            source = root / "Dockerfile"
            source.write_text("version one")
            with patch.object(
                demo_release,
                "git",
                side_effect=[b"revision\n", b" M Dockerfile\n", b"Dockerfile\0"],
            ):
                release = demo_release.snapshot(root, base, disposable=True)
            artifact = demo_release.verify(base, release)
            self.assertTrue(release["candidate"])
            source.write_text("version two")
            self.assertEqual((artifact / "Dockerfile").read_text(), "version one")
            (artifact / "Dockerfile").chmod(0o644)
            (artifact / "Dockerfile").write_text("substituted artifact")
            with self.assertRaises(demo_release.ReleaseError):
                demo_release.verify(base, release)
            artifact.chmod(0o700)

    def test_independent_cycles_empty_success_and_failure(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            (base / "manage.py").write_text(
                "import json, sys, time\n"
                "if sys.argv[1] == 'bad':\n"
                "    time.sleep(0.4)\n"
                "    sys.exit(1)\n"
                "print(json.dumps({'completed': 0}))\n"
            )
            previous = Path.cwd()
            os.chdir(base)
            try:
                with patch.object(periodic, "STATUS", base):
                    reconcile = periodic.Routine("reconciler", ["bad"], 1, 1, 600, 3)
                    cleanup = periodic.Routine("cleanup", ["ok"], 1, 1, 900, 3)
                    stop = threading.Event()
                    thread = threading.Thread(target=reconcile.cycle, args=(stop,))
                    thread.start()
                    cleanup.cycle(stop)
                    self.assertEqual(cleanup.state["state"], "idle")
                    self.assertTrue(thread.is_alive())
                    thread.join()
                    self.assertEqual(reconcile.state["state"], "failed")
                    self.assertEqual(reconcile.state["consecutive_failures"], 1)
            finally:
                os.chdir(previous)

    def test_thresholds_and_status(self):
        with tempfile.TemporaryDirectory() as temporary:
            with patch.object(periodic, "STATUS", Path(temporary)):
                routine = periodic.Routine("cleanup", ["test"], 300, 45, 900, 3)
                now = time.time()
                routine.state.update(last_success=now - 899, consecutive_failures=2)
                routine.save()
                self.assertFalse(periodic.diagnosis(routine, now)["delayed"])
                self.assertFalse(periodic.diagnosis(routine, now)["failing"])
                routine.state["consecutive_failures"] = 3
                routine.save()
                self.assertTrue(periodic.diagnosis(routine, now + 1)["delayed"])
                self.assertTrue(periodic.diagnosis(routine, now)["failing"])
                self.assertEqual(
                    json.loads(routine.path.read_text())["state"], "waiting"
                )
