"""Guarded execution of historical bodies, no duplicate domain assertions."""

import json
import os
import site
import subprocess
import sys
from pathlib import Path

import pytest

from .systemic_guards import WORKERS
from .systemic_support import preflight

pytestmark = pytest.mark.integration


def test_historical_foundation_real_worker(tmp_path, observed_events, monkeypatch):
    from .test_observability_foundation import test_A06_B06_cross_process_redis_worker

    preflight()
    original = subprocess.Popen
    owned = []

    def launch(command, **kwargs):
        if (
            command[1:3] != ["-m", "celery"]
            or "tests.observability_worker:app" not in command
        ):
            return original(command, **kwargs)
        env = kwargs["env"]
        env["PYTHONPATH"] = os.pathsep.join(
            [str(Path(__file__).resolve().parents[1]), *site.getsitepackages()]
        )
        process = original(
            [
                sys._base_executable,
                "-m",
                "tests.systemic_history_bootstrap",
                *command[3:],
            ],
            **kwargs,
        )
        WORKERS.add(process)
        from .systemic_support import record_owned_worker

        record_owned_worker(process, "tests.systemic_history_bootstrap")
        owned.append((process, command[command.index("-Q") + 1]))
        return process

    monkeypatch.setattr(subprocess, "Popen", launch)
    try:
        test_A06_B06_cross_process_redis_worker(tmp_path, observed_events)
    finally:
        for process, _ in owned:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=15)
            WORKERS.discard(process)
        preflight()
        import redis

        with redis.Redis.from_url(
            os.environ["BK023_BROKER"], socket_timeout=5
        ) as client:
            for process, queue in owned:
                assert process.poll() is not None and queue.startswith("bk022-")
                for tag, raw in client.hgetall("unacked").items():
                    if json.loads(raw)[2] == queue:
                        client.hdel("unacked", tag)
                        client.zrem("unacked_index", tag)
                client.delete(queue, "_kombu.binding." + queue)


def test_historical_cache_between_processes(monkeypatch):
    from .test_security_cache_integration import (
        test_redis_institution_bucket_shared_between_processes,
    )

    preflight()
    original = subprocess.Popen

    def launch(command, **kwargs):
        if (
            len(command) > 2
            and command[1] == "-c"
            and "enforce_institution_ai_limit" in command[2]
        ):
            command = [*command]
            command[2] = (
                "from tests.systemic_support import manifest,preflight;from tests.systemic_provider import install;install(manifest());preflight();\n"
                + command[2]
            )
        return original(command, **kwargs)

    monkeypatch.setattr(subprocess, "Popen", launch)
    test_redis_institution_bucket_shared_between_processes()
