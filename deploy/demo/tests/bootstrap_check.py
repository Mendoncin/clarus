"""Check two contenders, partial-state recovery and crash on an owned test stack."""

import argparse
import json
import os
import re
import secrets
import subprocess
import time
from contextlib import ExitStack
from pathlib import Path

COUNTS = """
import json, bootstrap
from apps.assistants.models import Assistant
from django.db import connection
with connection.cursor() as cursor:
    cursor.execute("SELECT count(*) FROM pg_locks WHERE locktype='advisory' AND granted AND classid=%s AND objid=%s", bootstrap.LOCK_KEY)
    locks = cursor.fetchone()[0]
print(json.dumps([bootstrap.Institution.objects.count(), bootstrap.User.objects.count(),
    Assistant.objects.count(), bootstrap.Document.objects.count(), locks]))
"""


def run(*args, check=True):
    return subprocess.run(
        args, check=check, capture_output=True, text=True, timeout=100
    )


def wait_for(check):
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if check():
            return
        time.sleep(0.15)
    raise AssertionError("A bounded bootstrap fixture did not reach its barrier.")


def exercise(args):
    prefix = f"{args.project}-n1-{secrets.token_hex(3)}"
    compose = [
        "docker",
        "compose",
        "--env-file",
        str(args.env_file),
        "-p",
        args.project,
        "-f",
        "compose.demo.yaml",
    ]

    def cmd(*arguments, **kwargs):
        return run(*compose, *arguments, **kwargs)

    def counts():
        result = cmd("run", "--rm", "-T", "--no-deps", "verify", "python", "-c", COUNTS)
        return json.loads(result.stdout)

    def verify(code):
        return cmd("run", "--rm", "-T", "--no-deps", "verify", "python", "-c", code)

    def boot(**kwargs):
        return cmd("run", "--rm", "-T", "--no-deps", "bootstrap", **kwargs)

    if args.scenario == "preserve":
        verify("""
import bootstrap
from apps.assistants.models import Assistant
from django.db import connection
with connection.cursor() as cursor:
    cursor.execute("SELECT current_database()")
    assert cursor.fetchone() == ("clarus_local",)
import json
import os
steps = json.loads(bootstrap.STATE.read_text())
assert Assistant.objects.filter(pk=steps["universidade/assistant"]["id"]).update(name="Edited by fixture")
bootstrap.Document.objects.filter(pk=steps["universidade/matricula.txt"]["id"]).delete()
user = bootstrap.User.objects.get(email="admin@universidade.example")
user.set_password("disposable-edited-password")
user.save(update_fields=["password"])
""")
        before = counts()
        boot()
        boot()
        assert counts() == before
        verify("""
import json, bootstrap
from apps.assistants.models import Assistant
steps = json.loads(bootstrap.STATE.read_text())
assert Assistant.objects.get(pk=steps["universidade/assistant"]["id"]).name == "Edited by fixture"
assert not bootstrap.Document.objects.filter(pk=steps["universidade/matricula.txt"]["id"]).exists()
assert bootstrap.User.objects.get(email="admin@universidade.example").check_password("disposable-edited-password")
""")
        print(
            "Repeated bootstrap preserved a renamed assistant, removed document and changed password."
        )
        return

    def start(stack, name, mode):
        identifier = f"{prefix}-{name}"
        cmd(
            "run",
            "-d",
            "--no-deps",
            "-T",
            "--name",
            identifier,
            "-e",
            "CLARUS_E1_FIXTURE=disposable-synthetic",
            "bootstrap",
            "python",
            "/opt/clarus-demo/tests/fixtures.py",
            identifier,
            mode,
        )
        stack.callback(run, "docker", "rm", "-f", identifier, check=False)
        return identifier

    def marker(container, identity, suffix):
        return not run(
            "docker",
            "exec",
            container,
            "test",
            "-f",
            f"/state/test-{identity}.{suffix}",
            check=False,
        ).returncode

    if args.scenario == "session-loss":
        before = counts()
        assert before == [2, 5, 2, 6, 0], "Use the completed crash fixture."
        with ExitStack() as stack:
            first = start(stack, "first", "before")
            wait_for(lambda: marker(first, first, "paused"))
            timed = start(stack, "timed", "timeout")
            assert run("docker", "wait", timed).stdout.strip() == "1"
            assert "Bootstrap ocupado" in run("docker", "logs", timed).stderr
            sql = (
                "SELECT pg_terminate_backend(pid) FROM pg_locks WHERE locktype='advisory'"
                " AND granted AND classid=1129070930 AND objid=1145392463"
            )
            assert (
                cmd(
                    "exec",
                    "-T",
                    "postgres",
                    "psql",
                    "-XAt",
                    "-U",
                    "clarus_admin",
                    "-d",
                    "clarus_local",
                    "-c",
                    sql,
                ).stdout.strip()
                == "t"
            )
            second = start(stack, "second", "continue")
            wait_for(lambda: marker(first, second, "started"))
            assert not marker(first, second, "exclusive")
            run("docker", "exec", first, "touch", f"/state/test-{first}.release")
            assert run("docker", "wait", first).stdout.strip() == "1"
            assert "sessão PostgreSQL" in run("docker", "logs", first).stderr
            assert run("docker", "wait", second).stdout.strip() == "0"
            assert counts() == before
        print(
            "Bounded contention and forced PostgreSQL session loss: stopped owner, clean successor, stable counts."
        )
        return

    assert counts() == [0, 0, 0, 0, 0], "Fresh dedicated database required."
    refused = cmd(
        "run",
        "--rm",
        "-T",
        "--no-deps",
        "-e",
        "DB_NAME=outside-demo",
        "bootstrap",
        check=False,
    )
    assert refused.returncode != 0 and "refused outside" in refused.stderr
    verify("""
import bootstrap
bootstrap.Institution.objects.create(slug="e1-foreign-fixture", name="Foreign fixture")
""")
    refused = boot(check=False)
    assert refused.returncode != 0 and "DEMO_STATE_MISMATCH" in refused.stderr
    assert counts() == [1, 0, 0, 0, 0]
    cmd(
        "exec",
        "-T",
        "postgres",
        "psql",
        "-X",
        "-v",
        "ON_ERROR_STOP=1",
        "-U",
        "clarus_admin",
        "-d",
        "clarus_local",
        "-c",
        "DELETE FROM institutions_institution WHERE slug = 'e1-foreign-fixture'",
    )
    print("Invalid database settings and foreign data without a journal were refused.")

    crashes = args.scenario in ("crash", "upload-crash")
    upload = args.scenario == "upload-crash"
    partial = [1, 3, 1, 1, 1] if upload else [1, 3, 0, 0, 1]
    with ExitStack() as stack:
        first = start(stack, "first", "upload" if upload else "pause")
        wait_for(lambda: marker(first, first, "paused"))
        assert counts() == partial, "Unexpected partial state or advisory lock"
        # In E1 this barrier followed creation of an institutional admin token.
        verify(
            "import bootstrap; from rest_framework.authtoken.models import Token; assert not Token.objects.exists()"
        )
        others = [start(stack, "second", "continue")]
        if crashes:
            others.append(start(stack, "third", "continue"))
        for item in others:
            wait_for(lambda: marker(first, item, "started"))
        assert all(not marker(first, item, "exclusive") for item in others)
        assert counts() == partial
        if crashes:
            run("docker", "kill", "--signal", "KILL", first)
        else:
            run("docker", "exec", first, "touch", f"/state/test-{first}.release")
        for item in [first, *others]:
            expected = "137" if item == first and crashes else "0"
            assert run("docker", "wait", item).stdout.strip() == expected
            output = run("docker", "logs", item)
            assert not any(
                value in output.stdout + output.stderr for value in args.secrets
            )
        assert counts() == [2, 5, 2, 6, 0]
    boot()
    assert counts() == [2, 5, 2, 6, 0]
    verify("""
import bootstrap
from rest_framework.authtoken.models import Token
assert not Token.objects.exists()
""")
    print("No administrative token at the former emission boundary or after recovery.")
    print(
        f"{len(others) + 1} concurrent bootstraps, partial rows, {args.scenario} and repeat: 2/5/2/6, no advisory locks."
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True)
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument(
        "--scenario",
        choices=("pair", "crash", "upload-crash", "session-loss", "preserve"),
        required=True,
    )
    args = parser.parse_args()
    if not re.fullmatch(r"clarus-demo-test-[a-z0-9]+", args.project):
        parser.error("Use an exclusive disposable project.")
    state = (
        Path.home()
        / ".local/state/clarus-demo-instances"
        / args.project.removeprefix("clarus-demo-test-")
    )
    if args.env_file != state / "demo.env" or args.env_file.is_symlink():
        parser.error("Use the canonical disposable instance credentials.")
    identity = json.loads((state / "identity.json").read_text())
    if identity["project"] != args.project or identity["phase"] != "bound":
        parser.error("Use a bound disposable E2 instance.")
    os.environ.update(
        DEMO_IMAGE="clarus:" + args.project,
        DEMO_INSTALLATION_ID=identity["installation"],
        DEMO_API_PORT=str(identity["ports"][0]),
        DEMO_HOST_PAGE_PORT=str(identity["ports"][1]),
    )
    args.secrets = [
        line.split("=", 1)[1] for line in args.env_file.read_text().splitlines()
    ]
    exercise(args)


if __name__ == "__main__":
    main()
