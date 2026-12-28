"""Supervise the local Celery process with bounded restart frequency."""

import json
import signal
import subprocess
import sys
import time


def report(event, **values):
    print(json.dumps({"event": event, **values}), file=sys.stderr, flush=True)


def main(command):
    child = None
    stopping = False

    def stop(signum, _frame):
        nonlocal stopping
        stopping = True
        if child is None or child.poll() is not None:
            raise SystemExit(0)
        child.send_signal(signum)

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    delay = 1
    while True:
        started = time.monotonic()
        child = subprocess.Popen(command)
        code = child.wait()
        report("worker.exited", exit_code=code, expected=stopping)
        if stopping:
            return 0
        if time.monotonic() - started >= 60:
            delay = 1
        report("worker.restart_scheduled", delay_seconds=delay)
        time.sleep(delay)
        delay = min(2 * delay, 60)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
