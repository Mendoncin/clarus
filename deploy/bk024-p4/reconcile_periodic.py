"""Independent bounded periodic jobs in the reconciler container."""

import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

STATUS = Path("/tmp/clarus-periodic-status")


def configured(name, default):
    value = int(os.environ.get(name, default))
    if not 1 <= value <= 86400:
        raise ValueError(name)
    return value


def event(name, kind, **details):
    print(json.dumps({"event": f"{name}.{kind}", **details}), flush=True)


class Routine:
    def __init__(self, name, command, interval, budget, stale_after, failures):
        self.name = name
        self.command = command
        self.interval = interval
        self.budget = budget
        self.stale_after = stale_after
        self.failure_threshold = failures
        self.path = STATUS / (name + ".json")
        self.state = {
            "started_at": time.time(),
            "last_success": None,
            "consecutive_failures": 0,
            "state": "waiting",
        }

    def save(self):
        temporary = self.path.with_suffix(".new")
        temporary.write_text(json.dumps(self.state, sort_keys=True))
        temporary.replace(self.path)

    def cycle(self, stop):
        self.state.update(state="running", cycle_started_at=time.time())
        self.save()
        code, result = None, {}
        with subprocess.Popen(
            [sys.executable, "manage.py", *self.command],
            stdout=subprocess.PIPE,
            text=True,
        ) as child:
            deadline = time.monotonic() + self.budget + 10
            while True:
                try:
                    output, _ = child.communicate(timeout=0.5)
                    code = child.returncode
                    break
                except subprocess.TimeoutExpired:
                    if time.monotonic() >= deadline:
                        child.terminate()
                        try:
                            child.communicate(timeout=5)
                        except subprocess.TimeoutExpired:
                            child.kill()
                            child.communicate()
                        code = 124
                        break
        if code == 0:
            try:
                result = json.loads(output.strip().splitlines()[-1])
                if not isinstance(result, dict):
                    raise ValueError
            except (ValueError, IndexError):
                code = 1
        if stop.is_set():
            self.state["state"] = "stopped"
        elif code or result.get("retry"):
            self.state["state"] = (
                "dependency_or_cleanup_failure" if result.get("retry") else "failed"
            )
            self.state["consecutive_failures"] += 1
            event(
                self.name,
                "cycle_failed",
                exit_code=code,
                consecutive_failures=self.state["consecutive_failures"],
            )
        else:
            if result.get("applicable") is False:
                health = "not_applicable"
            elif result.get("unavailable_source") or result.get("publication_failed"):
                health = "dependency_unavailable"
            elif result.get("internal_errors") or result.get("quarantined"):
                health = "intervention_required"
            elif any(result.values()):
                health = "healthy"
            else:
                health = "idle"
            self.state.update(
                last_success=time.time(), consecutive_failures=0, state=health
            )
            event(self.name, "cycle_completed", **result)
        if result.get("quarantined"):
            event(self.name, "quarantine", count=result["quarantined"])
        self.state["last_result"] = result
        self.save()

    def run(self, stop):
        while not stop.is_set():
            started = time.monotonic()
            try:
                self.cycle(stop)
            except OSError:
                self.state["state"] = "failed"
                self.state["consecutive_failures"] += 1
                self.save()
                event(self.name, "cycle_failed", reason="local_execution")
            stop.wait(max(self.interval - (time.monotonic() - started), 1))


def routines():
    return [
        Routine(
            "reconciler",
            ["reconcile_jobs"],
            configured("CLARUS_RECONCILE_INTERVAL_SECONDS", 30),
            configured("CLARUS_RECONCILE_MAX_SECONDS", 45),
            600,
            3,
        ),
        Routine(
            "cleanup",
            [
                "cleanup_document_objects",
                "--periodic",
                "--limit",
                "25",
                "--max-seconds",
                "45",
            ],
            configured("CLARUS_CLEANUP_INTERVAL_SECONDS", 300),
            45,
            900,
            3,
        ),
    ]


def diagnosis(routine, now):
    try:
        state = json.loads(routine.path.read_text())
        delayed = (
            now - (state["last_success"] or state["started_at"]) >= routine.stale_after
        )
        failing = state["consecutive_failures"] >= routine.failure_threshold
        return state | {"delayed": delayed, "failing": failing}
    except (OSError, ValueError, KeyError, TypeError):
        return {"state": "unavailable", "delayed": True, "failing": True}


def main():
    try:
        jobs = routines()
    except ValueError:
        event("periodic", "invalid_configuration")
        return 2
    if sys.argv[1:] in (["--health"], ["--status"]):
        states = {job.name: diagnosis(job, time.time()) for job in jobs}
        if sys.argv[1:] == ["--status"]:
            print(json.dumps(states, sort_keys=True))
        return int(
            any(
                s["delayed"] or s["failing"] or not s.get("last_success")
                for s in states.values()
            )
        )
    STATUS.mkdir(mode=0o700, exist_ok=True)
    import fcntl

    lock = (STATUS / "lock").open("w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        event("periodic", "already_running")
        return 2
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    threads = []
    for job in jobs:
        job.save()
        thread = threading.Thread(target=job.run, args=(stop,))
        thread.start()
        threads.append(thread)
    previous = {}
    try:
        while not stop.wait(1):
            for job, thread in zip(jobs, threads):
                current = diagnosis(job, time.time())
                alerted = (
                    not thread.is_alive() or current["delayed"] or current["failing"]
                )
                if alerted != previous.get(job.name, False):
                    event(
                        job.name,
                        "alert" if alerted else "alert_resolved",
                        delayed=current["delayed"],
                        failing=current["failing"],
                    )
                previous[job.name] = alerted
    finally:
        stop.set()
        for thread in threads:
            thread.join()
    return 0


if __name__ == "__main__":
    sys.exit(main())
