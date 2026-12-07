"""Provider determinism/finite vectors and egress checks without Django/database."""

import json
import math
import os
import subprocess
import sys
import unittest
from pathlib import Path

from .systemic_provider import vector


class ProviderTests(unittest.TestCase):
    def test_vectors_are_distinct_finite_and_cross_process(self):
        texts = ["prazo matricula EVID-A", "galaxia astronomia EVID-B"]
        expected = [vector(text) for text in texts]
        code = (
            "import json; from tests.systemic_provider import vector; print(json.dumps([vector(t) for t in "
            + repr(texts)
            + "]))"
        )
        env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1]))
        actual = json.loads(
            subprocess.check_output([sys.executable, "-c", code], env=env, text=True)
        )
        self.assertEqual(actual, expected)
        self.assertNotEqual(*actual)
        self.assertTrue(
            all(len(v) == 1536 and all(math.isfinite(x) for x in v) for v in actual)
        )
        self.assertAlmostEqual(sum(x * x for x in actual[0]), 1, places=6)

    def test_network_guard_rejects_external_and_unlisted_loopback(self):
        code = """
import socket
from tests.systemic_provider import install_network
install_network({"pg_port":19901,"redis_port":19902})
for target in [("api.openai.com",443),("8.8.8.8",443),("127.0.0.1",19903),("::1",443)]:
    try:
        socket.create_connection(target,timeout=0.1)
    except PermissionError:
        continue
    raise AssertionError("egress not blocked")
print("four targets blocked")
"""
        env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1]))
        output = subprocess.check_output(
            [sys.executable, "-c", code], env=env, text=True
        )
        self.assertIn("four targets blocked", output)
