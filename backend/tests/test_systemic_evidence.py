"""Candidate evidence includes UI assets; no services or Django bootstrap."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from .systemic_evidence import PytestEvidence, monotonic, sanitize, source_inventory


class BrowserSourceIdentityTests(unittest.TestCase):
    def test_nested_pytest_relative_temp_paths_are_private(self):
        for path in (
            r"..\..\PERSON~1\AppData\Local\Temp\tmp123\test_probe.py",
            r"..\\..\\PERSON~1\\AppData\\Local\\Temp\\tmp123\\test_probe.py",
        ):
            with self.subTest(path=path):
                self.assertNotIn("PERSON~1", sanitize(path))
                self.assertIn("[private-path]", sanitize(path))

    def test_frontend_changes_change_candidate_identity(self):
        names = (
            "backend/apps/widget/static/widget/js/main.js",
            "backend/apps/web/static/web/js/panel/render.js",
            "backend/apps/widget/templates/widget/frame.html",
            "backend/apps/web/static/web/css/panel.css",
            "backend/templates/base.html",
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in names:
                f = root / name
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(b"original")
            before = source_inventory(root)
            self.assertEqual(set(before), set(names))
            for name in names:
                with self.subTest(name=name):
                    (root / name).write_bytes(b"mutation")
                    after = source_inventory(root)
                    self.assertNotEqual(before[name], after[name])
                    self.assertEqual(
                        {n for n in before if before[n] != after[n]}, {name}
                    )
                    (root / name).write_bytes(b"original")


class CollectorClockIsolationTests(unittest.TestCase):
    def test_exhausted_product_clock_preserves_checkpoint_and_session_result(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "pytest-results.json"
            collector = PytestEvidence(path)
            collector.selected = ["backend/tests/test_clock.py::test_clock"]
            collector.last_checkpoint = monotonic() - 31
            report = SimpleNamespace(
                nodeid=collector.selected[0],
                when="call",
                outcome="passed",
                duration=0.1,
                failed=False,
            )
            # The unchanged historical G07 test exhausts its replacement on the
            # shared time module before pytest emits its call-phase report.
            with patch("time.monotonic", side_effect=StopIteration):
                collector.pytest_runtest_logreport(report)
                checkpoint = json.loads(path.read_text())
                self.assertFalse(checkpoint["complete"])
                self.assertEqual(checkpoint["counts"]["passed"], 1)
                collector.pytest_sessionfinish(SimpleNamespace(testscollected=1), 0)
            final = json.loads(path.read_text())
            self.assertTrue(final["complete"])
            self.assertEqual(final["exit_code"], 0)
            self.assertEqual(final["counts"]["not_run"], 0)
            self.assertEqual(final["reports"][0]["seconds"], 0.1)
