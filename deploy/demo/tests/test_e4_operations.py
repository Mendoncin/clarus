"""Unit tests of release capture, independent routines and alert thresholds."""

import importlib.util
import io
import json
import os
import socket
import sys
import tempfile
import threading
import time
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import demo_backup  # noqa: E402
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

    def upgrade_demo(self, *, plan=True):
        """Run the real upgrade() and port_check() around recorded side effects."""
        target = {"content": "target", "tag": "target:tag", "image": "sha256:target"}
        identity = {"phase": "bound", "seeded": True}
        if plan:
            identity["upgrade"] = {"phase": "prepared", "target": target}
        containers = {name: [name + "-id"] for name in SERVICES}
        demo = Mock(
            identity=identity,
            release=None,
            running={},
            values={"DEMO_SECRET_KEY": "secret"},
            release_base=Path("/nonexistent"),
        )

        def inventory():
            return {"volume": {}, "network": {}, "container": dict(containers)}

        def docker(*args, **kwargs):
            if args[:2] == ("container", "rm"):
                del containers[args[2].removesuffix("-id")]
            return target["image"]

        demo.inventory.side_effect = inventory
        demo.docker.side_effect = docker
        demo.temporary_guard.side_effect = lambda *args, **kwargs: nullcontext(Mock())
        demo.upgrade_differences.return_value = []
        demo.sign_upgrade.side_effect = lambda plan: Demo.sign_upgrade(demo, plan)
        demo.port_check.side_effect = lambda: Demo.port_check(demo)
        # Real loopback listeners, never the fixed ports of the main demo.
        listeners = [socket.socket() for _ in range(2)]
        for listener in listeners:
            self.addCleanup(listener.close)
            listener.bind(("127.0.0.1", 0))
        demo.ports = tuple(item.getsockname()[1] for item in listeners)
        for listener in listeners:
            listener.close()
        return demo, containers, inventory

    def occupy(self, port):
        listener = socket.socket()
        self.addCleanup(listener.close)
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(("127.0.0.1", port))
        listener.listen(1)
        return listener

    def run_upgrade(self, demo, inventory):
        with patch("demo_release.verify"):
            Demo.upgrade(demo, inventory())

    def assert_still_prepared(self, demo):
        self.assertEqual(demo.identity["upgrade"]["phase"], "prepared")
        demo.sign_upgrade.assert_not_called()
        demo.adopt_release.assert_not_called()
        demo.save_identity.assert_not_called()
        demo.up.assert_not_called()

    def test_upgrade_refuses_stale_backup_before_removing_containers(self):
        demo, containers, inventory = self.upgrade_demo()
        demo.upgrade_differences.return_value = ["broker", "media"]
        with self.assertRaisesRegex(Failure, "desatualizado: broker, media"):
            self.run_upgrade(demo, inventory)
        self.assertEqual(set(containers), set(SERVICES))
        self.assert_still_prepared(demo)

    def test_upgrade_refuses_state_changed_during_removal(self):
        demo, containers, inventory = self.upgrade_demo()
        demo.upgrade_differences.side_effect = [[], ["postgres"]]
        with self.assertRaisesRegex(Failure, "Estado mudou durante a retirada"):
            self.run_upgrade(demo, inventory)
        self.assertEqual(containers, {})
        self.assert_still_prepared(demo)

    def test_upgrade_occupied_port_never_records_deploying(self):
        for index in range(2):
            # Occupied from the start: a prepared plan stops before the comparison.
            with self.subTest(moment="start", port=index):
                demo, containers, inventory = self.upgrade_demo()
                with self.occupy(demo.ports[index]):
                    with self.assertRaisesRegex(Failure, "Porta local ocupada"):
                        self.run_upgrade(demo, inventory)
                demo.upgrade_differences.assert_not_called()
                self.assertEqual(set(containers), set(SERVICES))
                self.assert_still_prepared(demo)
            # Occupied while each of the two backup comparisons is running.
            for comparison, remaining in ((1, set(SERVICES)), (2, set())):
                with self.subTest(moment=comparison, port=index):
                    demo, containers, inventory = self.upgrade_demo()
                    held = []

                    def differences(*args):
                        if demo.upgrade_differences.call_count == comparison:
                            held.append(self.occupy(demo.ports[index]))
                        return []

                    demo.upgrade_differences.side_effect = differences
                    with self.assertRaisesRegex(Failure, "Porta local ocupada"):
                        self.run_upgrade(demo, inventory)
                    self.assertEqual(set(containers), remaining)
                    self.assert_still_prepared(demo)
                    # Releasing the port lets the same plan resume.
                    held[0].close()
                    demo.upgrade_differences.side_effect = None
                    self.run_upgrade(demo, inventory)
                    self.assertEqual(demo.identity["upgrade"]["phase"], "deploying")
                    demo.up.assert_called_once()

    def test_new_upgrade_checks_ports_before_touching_the_source(self):
        demo, containers, inventory = self.upgrade_demo(plan=False)
        with self.occupy(demo.ports[1]):
            with self.assertRaisesRegex(Failure, "Porta local ocupada"):
                self.run_upgrade(demo, inventory)
        demo.select_legacy.assert_not_called()
        demo.build_demo_image.assert_not_called()
        demo.down.assert_not_called()
        self.assertEqual(set(containers), set(SERVICES))
        self.assertNotIn("upgrade", demo.identity)

    def test_upgrade_records_deploying_only_after_the_last_check(self):
        demo, containers, inventory = self.upgrade_demo()
        demo.adopt_release.side_effect = lambda target: self.assertEqual(
            (demo.identity["upgrade"]["phase"], demo.port_check.call_count, containers),
            ("deploying", 3, {}),
        )
        self.run_upgrade(demo, inventory)
        demo.adopt_release.assert_called_once()
        demo.up.assert_called_once()

    def test_deploying_resumes_the_recorded_target_and_cannot_be_cancelled(self):
        demo, containers, inventory = self.upgrade_demo()
        plan = demo.identity["upgrade"]
        plan["phase"] = "deploying"
        demo.release = {"content": "other"}
        with self.assertRaisesRegex(Failure, "Destino do upgrade divergente"):
            self.run_upgrade(demo, inventory)
        demo.up.assert_not_called()
        demo.release = plan["target"]
        self.run_upgrade(demo, inventory)
        demo.up.assert_called_once()
        self.assertEqual(set(containers), set(SERVICES))
        demo.verify_prepared_upgrade.side_effect = lambda *args: (
            Demo.verify_prepared_upgrade(demo, *args)
        )
        with self.assertRaisesRegex(Failure, "possivelmente iniciada"):
            Demo.cancel_upgrade(demo, inventory())
        self.assertEqual(demo.identity["upgrade"]["phase"], "deploying")
        demo.save_identity.assert_not_called()

    def test_repeated_cancellations_keep_every_authenticated_record(self):
        demo, _, inventory = self.upgrade_demo()
        demo.project, demo.disposable = "test", True
        del demo.identity["upgrade"]
        saved = []
        demo.save_identity.side_effect = lambda: saved.append(
            json.loads(json.dumps(demo.identity))
        )
        records = []
        for backup in ("first", "second", "third"):
            demo.identity["upgrade"] = {
                "phase": "prepared",
                "target": {"content": "target"},
                "backup": backup,
            }
            with patch("sys.stdin", io.StringIO("CANCEL-UPGRADE test target\n")):
                Demo.cancel_upgrade(demo, inventory())
            records.append(
                json.loads(json.dumps(demo.identity["last_cancelled_upgrade"]))
            )
        self.assertEqual(len(saved), 3)
        self.assertNotIn("cancelled_upgrades", saved[0])
        for count, identity in enumerate(saved, 1):
            history = identity.get("cancelled_upgrades", [])
            self.assertEqual(
                [*history, identity["last_cancelled_upgrade"]], records[:count]
            )
            self.assertNotIn("upgrade", identity)
        self.assertEqual(
            [record["backup"] for record in records], ["first", "second", "third"]
        )
        for record in records:
            self.assertEqual(record["phase"], "cancelled")
            body = {key: value for key, value in record.items() if key != "mac"}
            self.assertEqual(record["mac"], demo_backup.signature(demo, body))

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
