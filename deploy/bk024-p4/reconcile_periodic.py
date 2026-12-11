"""Local launcher and heartbeat check for the PostgreSQL reconciliation command."""

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

HEARTBEAT = Path("/tmp/clarus-reconcile-heartbeat")


def configured(name, default):
    value = int(os.environ.get(name, default))
    if not 1 <= value <= 86400:
        raise ValueError(name)
    return value


def main():
    try:
        interval = configured("CLARUS_RECONCILE_INTERVAL_SECONDS", 30)
        budget = configured("CLARUS_RECONCILE_MAX_SECONDS", 45)
    except ValueError:
        print('{"event":"reconciler.invalid_configuration"}', file=sys.stderr)
        return 2
    if sys.argv[1:] == ["--health"]:
        try:
            return int(
                time.time() - HEARTBEAT.stat().st_mtime > 2 * (interval + budget + 10)
            )
        except FileNotFoundError:
            return 1

    def stop(_signal, _frame):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, stop)
    while True:
        started = time.monotonic()
        with subprocess.Popen([sys.executable, "manage.py", "reconcile_jobs"]) as child:
            try:
                code = child.wait(timeout=budget + 10)
            except (subprocess.TimeoutExpired, SystemExit):
                child.kill()
                child.wait()
                if sys.exc_info()[0] is SystemExit:
                    raise
                code = 124
        if code == 0:
            temporary = HEARTBEAT.with_suffix(".new")
            temporary.write_text("ok\n")
            temporary.replace(HEARTBEAT)
        else:
            print(
                json.dumps({"event": "reconciler.cycle_failed", "exit_code": code}),
                file=sys.stderr,
                flush=True,
            )
        time.sleep(max(interval - (time.monotonic() - started), 1))


if __name__ == "__main__":
    sys.exit(main())
