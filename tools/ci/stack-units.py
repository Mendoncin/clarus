"""Exercise the unit's decisions quickly, with fixtures instead of Docker.

``ops-host.py`` proves the same unit against a real daemon and the real entry
points. This one needs neither Docker nor root and uses its own unit names.
"""

import argparse
import fcntl
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "ops/systemd"
START = [
    "up -d --wait broker cache",
    "run --rm --no-deps -T api python manage.py readiness",
    *[
        "up -d --no-deps --wait " + service
        for service in ("worker", "reconciler", "api", "ingress")
    ],
]
STOP = [
    "stop " + service
    for service in ("ingress", "api", "reconciler", "worker", "cache", "broker")
]
# State is one file per running service. "silent" imitates a socket whose daemon
# never answers.
DOCKER = """#!/usr/bin/python3
import sys, time
from pathlib import Path
tmp, args = Path({tmp!r}), sys.argv[1:]
if (tmp / "silent").exists():
    time.sleep(60)
state = tmp / "running"
def log(text):
    with (tmp / "events").open("a") as out:
        out.write(text + "\\n")
if args[0] == "compose":
    args = args[3:]
    log(" ".join(args))
    if args[0] == "up":
        for name in args[args.index("--wait") + 1:]:
            (state / name).touch()
elif args[0] == "ps" and "--format" in args:
    for path in state.iterdir():
        print(path.name + "|running|Up")
elif args[0] == "ps":
    name = args[-1].rsplit("=", 1)[1]
    if (state / name).exists():
        print(name)
elif args[0] == "stop":
    log("stop " + args[1])
    if (tmp / "slow").exists():
        time.sleep(60)
    (state / args[1]).unlink()
"""


def script(path, source):
    path.write_text(source)
    path.chmod(0o700)
    return str(path)


def replaced(text, changes):
    for old, new in changes.items():
        assert old in text, old
        text = text.replace(old, new)
    return text


def qualify(tmp, system):
    runtime = Path("/run") if system else Path(os.environ["XDG_RUNTIME_DIR"])
    units = runtime / ("systemd/system" if system else "systemd/user")
    units.mkdir(exist_ok=True, parents=True)
    prefix = tmp.name.lower()
    stack, volume, daemon = [
        f"{prefix}-{suffix}.service" for suffix in ("stack", "volume", "docker")
    ]
    ctl = ["systemctl"] if system else ["systemctl", "--user"]

    def control(*args, check=True):
        return subprocess.run(
            [*ctl, *args], check=check, capture_output=True, text=True
        )

    def show(name):
        return control("show", "-p", name, "--value", stack).stdout.strip()

    def until(condition, what, limit=20):
        deadline = time.monotonic() + limit
        while not condition():
            assert time.monotonic() < deadline, (what, events())
            time.sleep(0.1)

    def events(clear=False):
        path = tmp / "events"
        lines = path.read_text().splitlines() if path.exists() else []
        if clear:
            path.write_text("")
        return lines

    def start_failure():
        control("reset-failed", stack, check=False)
        assert control("start", stack, check=False).returncode

    plan = tmp / "plan.json"
    script(
        tmp / "check-phase",
        replaced(
            (SOURCE / "check-phase").read_text(),
            {"/srv/clarus/deploy/plan.json": str(plan)},
        ),
    )
    guard = script(tmp / "guard", f"#!/bin/sh\ntest -e {tmp}/validated\n")
    (tmp / "systemd").mkdir()
    script(
        tmp / "systemd/prepare",
        f"#!/bin/sh\necho prepare >> {tmp}/events\ntest ! -e {tmp}/prepare-failure\n",
    )
    script(tmp / "docker", DOCKER.format(tmp=str(tmp)))
    (tmp / "running").mkdir()
    (tmp / "live").mkdir()
    for service in ("api", "worker", "reconciler"):
        (tmp / "live" / f"{service}.env").write_text("SYNTHETIC=1\n")
    script(
        tmp / "stack",
        replaced(
            (SOURCE / "stack").read_text(),
            {
                "/run/clarus/live": f"{tmp}/live",
                "/run/clarus-operation.lock": f"{tmp}/lock",
                "/srv/clarus/deploy/plan.json": str(plan),
                "/usr/local/sbin/clarus-mount-data": guard,
                '["/usr/bin/mountpoint", "-q", "/srv/clarus"]': f"[{guard!r}]",
                "/opt/clarus-ops/compose.yaml": str(tmp / "compose.yaml"),
                "STOP_BUDGET = 480": "STOP_BUDGET = 6",
                "PROBE_TIMEOUT = 5": "PROBE_TIMEOUT = 1",
                "WATCH_INTERVAL = 5": "WATCH_INTERVAL = 0.5",
                "LOCK_WAIT = 240": "LOCK_WAIT = 2",
            },
        ),
    )
    text = replaced(
        (SOURCE / "clarus-stack.service").read_text(),
        {
            "clarus-data.service": volume,
            "docker.service": daemon,
            "/opt/clarus-ops/systemd/stack": f"{tmp}/stack",
            "/opt/clarus-ops": str(tmp),
            "/etc/clarus/stack.env": f"{tmp}/env",
            "RuntimeDirectory=clarus": "RuntimeDirectory=" + prefix,
            "RestartSec=30": "RestartSec=1",
            "StartLimitBurst=6": "StartLimitBurst=3",
        },
    )
    (tmp / "env").write_text(f"PATH={tmp}:/usr/bin:/bin\n")
    # RemainAfterExit follows the approved volume unit.
    fixtures = {
        stack: text,
        volume: f"[Service]\nType=oneshot\nExecStart={guard}\nRemainAfterExit=no\n",
        daemon: "[Service]\nExecStart=/bin/sleep infinity\nRestart=always\nRestartSec=1\n",
    }
    for key, data in fixtures.items():
        with (units / key).open("x") as f:
            f.write(data)

    try:
        control("daemon-reload")
        start_failure()
        assert not events()
        control("stop", stack)
        (tmp / "validated").touch()

        plan.write_text(json.dumps({"phase": "deploying"}))
        start_failure()
        time.sleep(3)
        assert not events() and show("ActiveState") == "failed"
        assert show("ExecMainStatus") == "78" and show("NRestarts") == "0"
        plan.write_text(json.dumps({"phase": "completed"}))

        # A refused invocation reaches ExecStopPost while the deployment
        # holds the same lock. Neither its containers nor runtime are ours.
        runtime_generation = runtime / prefix / "authorized-generation"
        plan.write_text(json.dumps({"phase": "deploying"}))
        with (tmp / "lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            for service in (
                "api",
                "worker",
                "reconciler",
                "broker",
                "cache",
                "ingress",
            ):
                (tmp / "running" / service).touch()
            runtime_generation.touch()
            start_failure()
            assert not events() and len(list((tmp / "running").iterdir())) == 6
            assert runtime_generation.is_file() and show("ExecMainStatus") == "1"
        start_failure()
        assert not events() and len(list((tmp / "running").iterdir())) == 6
        assert runtime_generation.is_file() and show("ExecMainStatus") == "78"
        plan.write_text(json.dumps({"phase": "completed"}))
        for item in (tmp / "running").iterdir():
            item.unlink()
        runtime_generation.unlink()

        (tmp / "prepare-failure").touch()
        start_failure()
        until(lambda: show("ActiveState") == "failed", "bounded attempts")
        attempts = events(clear=True)
        assert attempts == ["prepare"] * 3, attempts
        (tmp / "prepare-failure").unlink()
        time.sleep(2)
        assert not events() and show("ActiveState") == "failed"

        control("reset-failed", stack)
        control("start", stack)
        assert events(clear=True) == ["prepare", *START]

        control("restart", daemon)
        until(lambda: show("ActiveState") == "active", "daemon restart")
        assert events(clear=True) == [*STOP, "prepare", *START]

        # The lost service has nothing to stop. Everything else goes through
        # the ordered stop before the whole start is repeated.
        (tmp / "running/api").unlink()
        until(lambda: events()[-1:] == START[-1:], "coordinated recovery")
        until(lambda: show("ActiveState") == "active", "coordinated recovery")
        assert events(clear=True) == [
            *[line for line in STOP if line != "stop api"],
            "prepare",
            *START,
        ]

        (tmp / "slow").touch()
        began = time.monotonic()
        control("stop", stack)
        took = time.monotonic() - began
        assert 6 <= took < 12 and show("ActiveState") == "failed", took
        (tmp / "slow").unlink()
        print(f"Budget of 6 s: incomplete stop ended in {took:.1f} s")

        control("reset-failed", stack)
        control("start", stack)
        (tmp / "silent").touch()
        began = time.monotonic()
        control("stop", stack)
        took = time.monotonic() - began
        assert took < 10 and show("ActiveState") == "failed", took
        assert len(list((tmp / "running").iterdir())) == 6
        (tmp / "silent").unlink()
        print(f"Silent daemon: unknown stop ended in {took:.1f} s")

        control("reset-failed", stack)
        events(clear=True)
        control("start", stack)
        assert events(clear=True) == ["prepare", *STOP, *START]
        control("stop", stack)
        time.sleep(3)
        assert events() == STOP and show("ActiveState") == "inactive"
        print(
            "Refusals, bounded attempts, start and stop order, recovery and requested stop verified"
        )
    finally:
        for key in fixtures:
            control("stop", key, check=False)
            control("clean", "--what=runtime", key, check=False)
            control("reset-failed", key, check=False)
            (units / key).unlink()
        control("daemon-reload")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--hosted", action="store_true", help="use the system manager")
    hosted = parser.parse_args().hosted
    if hosted and (
        os.getuid() != 0 or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted"
    ):
        raise SystemExit("requires a GitHub-hosted runner")
    with tempfile.TemporaryDirectory(prefix="clarus-units-") as tmp:
        qualify(Path(tmp), hosted)
