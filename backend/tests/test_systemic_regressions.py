"""Compatibility adapter: execute the pinned X-01 body without changing its source."""

import json
import os
import site
import subprocess
import sys
from pathlib import Path

import pytest

from . import test_observability_x01 as historical
from .systemic_guards import WORKERS
from .systemic_p2_support import evidence
from .systemic_support import preflight

tenants = historical.tenants
pytestmark = [pytest.mark.integration, pytest.mark.django_db(transaction=True)]


def test_X01_unchanged_body_with_owned_guarded_worker(
    tenants,
    settings,
    tmp_path,
    observed_events,
    monkeypatch,
):
    preflight()
    monkeypatch.setenv("CLARUS_INTEGRATION_BROKER_URL", os.environ["BK023_BROKER"])
    original = subprocess.Popen
    owned = []

    def launch(command, **kwargs):
        if command[1:3] != ["-m", "celery"]:
            return original(command, **kwargs)
        assert "tests.observability_x01_worker:app" in command
        command = [
            sys._base_executable,
            "-m",
            "tests.systemic_x01_bootstrap",
            *command[3:],
        ]
        env = kwargs["env"]
        env["PYTHONPATH"] = os.pathsep.join(
            [str(Path(__file__).resolve().parents[1]), *site.getsitepackages()]
        )
        process = original(command, **kwargs)
        WORKERS.add(process)
        from .systemic_support import record_owned_worker

        record_owned_worker(process, "tests.systemic_x01_bootstrap")
        owned.append((process, command[command.index("-Q") + 1]))
        return process

    monkeypatch.setattr(subprocess, "Popen", launch)
    try:
        historical.test_X01_request_id_only_real_redis_worker(
            tenants, settings, tmp_path, observed_events
        )
    finally:
        for process, queue in owned:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=15)
            WORKERS.discard(process)
        preflight()
        # The pinned Windows X01 body terminates its worker immediately after
        # terminal observation. Remove only reservations of its exact owned queue
        # after that process is confirmed stopped, never another suite's rows.
        import redis

        removed = 0
        with redis.Redis.from_url(os.environ["BK023_BROKER"]) as client:
            for process, queue in owned:
                assert process.poll() is not None and queue.startswith("bk022-x01-")
                for tag, raw in client.hgetall("unacked").items():
                    _, _, routing = json.loads(raw)
                    if routing == queue:
                        client.hdel("unacked", tag)
                        client.zrem("unacked_index", tag)
                        removed += 1
                client.delete(queue, "_kombu.binding." + queue)
                assert not any(
                    json.loads(raw)[2] == queue
                    for raw in client.hgetall("unacked").values()
                )
        evidence(
            "X01-cleanup",
            owned_workers_stopped=True,
            exact_queue_cleanup=True,
            reservations_removed=removed,
        )
