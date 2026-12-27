"""Qualify deployment.py on a disposable systemd host with its own Docker daemon."""

import errno
import json
import os
import pty
import re
import runpy
import select
import signal
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "ops/deploy"))
import artifact  # noqa: E402

HOST = runpy.run_path(str(ROOT / "tools/ci/ops-host.py"))
sh, out, say, until = (HOST[name] for name in ("sh", "out", "say", "until"))
show, ids, port_open = (HOST[name] for name in ("show", "ids", "port_open"))
UNIT, LAB, OPS, PLAN = (HOST[name] for name in ("UNIT", "LAB", "OPS", "PLAN"))
RELEASE = LAB / "release"
CREATED = "2026-12-26T00:00:00Z"

# The simulated authority keeps the original, operation-scoped mock RDS/S3
# evidence on disk and independently reads it again when asked to revalidate.
# The real operator still probes PostgreSQL and proves shutdown itself.
AUTHORITY = """#!/usr/bin/python3
import hashlib, json, sys, time, socket
from datetime import datetime, timedelta, timezone
from pathlib import Path
root = Path(__ROOT__)
request = json.load(sys.stdin)
plan = request["plan"]
action = sys.argv[1]
now = datetime.now(timezone.utc)
def digest(data):
    return hashlib.sha256(data).hexdigest()
def setting(key, default=""):
    path = root / key
    return path.read_text() if path.exists() else default
op = root / ("snapshot-" + plan["operation"])
record = op.with_suffix(".json")
if action == "preflight":
    result = dict.fromkeys(("rds","s3","secrets","certificates","compatibility","writers_controlled"), True)
    result["origin_present"] = (root / "installed").exists()
elif action == "source":
    result = {"fingerprint": digest(setting("generation", "original").encode())}
elif action == "backup":
    if not record.exists():
        op.write_text(json.dumps({"point": op.name, "source": plan["source"], "operation": plan["operation"]}))
        record.write_text(json.dumps({
            "identity": plan["identity"], "source": plan["source"], "operation": plan["operation"],
            "database_point": op.name, "document_inventory": digest(b"synthetic-inventory"),
            "evidence_sha256": digest(op.read_bytes()), "verified_at": now.isoformat(),
            "expires_at": (now + timedelta(seconds=int(setting("ttl", "1800")))).isoformat(),
            "verified": True, "restorable": True,
        }))
    result = json.loads(record.read_text())
elif action == "revalidate-backup":
    original = plan["backup"]
    original_bytes = (json.dumps(original, sort_keys=True, separators=(",", ":")) + "\\n").encode()
    assert json.loads(record.read_text()) == original
    challenge = request["challenge"]
    binding = dict(challenge)
    if setting("revalidation") == "replacement":
        binding["original_sha256"] = digest(b"subsequent-snapshot")
    result = {
        "binding": binding, "available": op.is_file(),
        "integrity_verified": op.is_file() and digest(op.read_bytes()) == original["evidence_sha256"],
        "eligible": setting("revalidation") != "ineligible" and digest(original_bytes) == challenge["original_sha256"],
        "evidence_sha256": digest(json.dumps(binding, sort_keys=True).encode()),
        "verified_at": now.isoformat(), "expires_at": (now + timedelta(minutes=10)).isoformat(),
    }
elif action == "smoke":
    if setting("smoke") == "interrupt":
        (root / "in-smoke").touch()
        time.sleep(60)
    with socket.create_connection(("127.0.0.1", 443), 3):
        result = {"passed": setting("smoke") == "pass"}
else:
    result = {"compatible": True}
print(json.dumps(result))
"""


def setting(name, value=None):
    path = LAB / name
    if value is None:
        path.unlink(missing_ok=True)
    else:
        path.write_text(value)


def setup(image):
    os.umask(0o022)
    HOST["setup"](image)
    values = HOST["lab_secrets"]()
    owner = values.pop("owner")
    sh(
        "docker",
        "network",
        "create",
        "-o",
        "com.docker.network.bridge.name=br-clarus-aws",
        "clarus_aws",
    )
    HOST["start_ssm"](values)
    HOST["start_database"](owner, values["app"])

    def git(*args):
        return out("git", "-c", f"safe.directory={ROOT}", *args, cwd=ROOT)

    commit, tree = git("rev-parse", "HEAD"), git("rev-parse", "HEAD^{tree}")
    lab_image = LAB / "release-image"
    lab_image.mkdir()
    (lab_image / "Dockerfile").write_text(
        "FROM clarus-lab/app\n"
        f"LABEL org.opencontainers.image.revision={commit} "
        f"org.opencontainers.image.version=lab org.opencontainers.image.created={CREATED}\n"
    )
    sh("docker", "build", "--provenance=false", "-t", "clarus-lab/app", lab_image)
    repository = "clarus-lab/app"
    references = json.loads(
        out("docker", "image", "inspect", "-f", "{{json .RepoDigests}}", repository)
    )
    (reference,) = [item for item in references if item.startswith(repository + "@")]
    image_digest = reference.split("@", 1)[1]
    env_path = Path("/etc/clarus/stack.env")
    env_path.write_text(
        re.sub(r"APP_SHA256=.*", "APP_SHA256=" + image_digest[7:], env_path.read_text())
    )
    Path("/srv/clarus/.clarus-volume-v1").write_text(
        '{"version":1,"environment":"staging","volume_id":"vol-0123456789abcdef0","uuid":"lab"}'
    )
    identity = {
        "commit": commit,
        "tree": tree,
        "image": image_digest,
        "version": "lab",
        "created": CREATED,
    }
    migrations = artifact.image_migrations(
        lambda *args: subprocess.check_output(args), reference, identity
    )
    files = {
        name: (
            0o755 if name in artifact.EXECUTABLE else 0o644,
            (OPS / name[4:]).read_bytes(),
        )
        for name in artifact.PATHS
    }
    builder = runpy.run_path(str(ROOT / "tools/ci/release.py"))
    fingerprint = builder["write_release"](files, migrations, identity, RELEASE)
    attest = Path("/etc/clarus/deploy-evidence")
    attest.write_text(AUTHORITY.replace("__ROOT__", repr(str(LAB))))
    attest.chmod(0o700)
    say(
        f"release={fingerprint} image={image_digest} effective migrations={len(migrations)}"
    )
    return fingerprint, migrations, files, identity


def operator(
    action,
    fingerprint,
    operation=None,
    *,
    mode="yes",
    on_prompt=None,
    hangup=None,
    release=RELEASE,
):
    args = [
        "/usr/bin/python3",
        str(OPS / "deploy/deployment.py"),
        action,
        str(release),
        "--manifest-sha256",
        fingerprint,
    ]
    if operation is not None:
        args += ["--operation", f"{operation:032x}"]
    environment = HOST["lab_env"]()
    secret = HOST["lab_secrets"]()["owner"]
    owner = json.dumps({"environment": "staging", "owner": secret}).encode()
    if mode == "no-tty":
        process = subprocess.run(
            args,
            env=environment,
            input=owner,
            capture_output=True,
            start_new_session=True,
            timeout=120,
        )
        transcript, code = process.stdout + process.stderr, process.returncode
    else:
        reader, writer = os.pipe()
        os.write(writer, owner)
        os.close(writer)
        pid, terminal = pty.fork()
        if pid == 0:
            os.dup2(reader, 0)
            os.close(reader)
            os.execve(args[0], args, environment)
        os.close(reader)
        transcript = b""
        prompted = 0
        try:
            deadline = time.monotonic() + 450
            while True:
                if hangup and hangup():
                    # Losing the session closes the terminal for real. A shell
                    # may forward a second SIGHUP while the cleanup runs.
                    os.close(terminal)
                    terminal = None
                    time.sleep(0.2)
                    os.killpg(pid, signal.SIGHUP)
                    break
                assert time.monotonic() < deadline, "operator timed out"
                if not select.select([terminal], [], [], 0.2)[0]:
                    continue
                try:
                    chunk = os.read(terminal, 8192)
                except OSError as error:
                    if error.errno != errno.EIO:
                        raise
                    break
                if not chunk:
                    break
                transcript += chunk
                prompts = list(
                    re.finditer(rb"Type ([^\r\n]+?) to continue: ", transcript)
                )
                for prompt in prompts[prompted:]:
                    if on_prompt:
                        on_prompt(prompt[1])
                    if mode == "refuse-revalidation" and prompt[1].startswith(
                        b"REVALIDATE"
                    ):
                        response = b"wrong\n"
                    else:
                        response = {
                            "wrong": b"wrong\n",
                            "eof": b"\x04",
                            "interrupt": b"\x03",
                        }.get(mode, prompt[1] + b"\n")
                    os.write(terminal, response)
                prompted = len(prompts)
            code = os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])
        finally:
            if terminal is not None:
                os.close(terminal)
    assert secret.encode() not in transcript
    say(f"{action} mode={mode} exit={code}")
    print(transcript.decode(errors="replace").strip()[-2000:], flush=True)
    return code, transcript.decode(errors="replace")


def state(expected_phase=None):
    current = json.loads(PLAN.read_text()) if PLAN.exists() else {}
    if expected_phase:
        assert current["phase"] == expected_phase, current.get("phase")
    say(
        f"phase={current.get('phase')} stop={current.get('stop')} step={current.get('step')}"
    )
    return current


def schema_rows():
    value = HOST["sql"](
        "SELECT app || '.' || name FROM django_migrations ORDER BY app, name",
        "clarus_local",
    )
    return value.splitlines()


def supervised(fingerprint, *, duration=0):
    current = state("completed")
    assert current["active"]["manifest_sha256"] == fingerprint
    before = current["handoff"]
    assert set(before) == set(ids())
    until(
        lambda: show("ActiveState") == "active" and HOST["healthy"](),
        100,
        "systemd handoff",
    )
    deadline = time.monotonic() + duration
    while True:
        running = ids()
        # The plan records the short IDs printed by docker ps.
        assert set(running) == set(before) and all(
            running[name].startswith(short) for name, short in before.items()
        )
        assert show("ActiveState") == "active" and show("NRestarts") == "0"
        assert port_open()
        if time.monotonic() >= deadline:
            break
        time.sleep(2)
    manifest, files = artifact.read_release(RELEASE, fingerprint)
    assert manifest["image"] == current["target"]["image"]
    artifact.verify_extracted(files, PLAN.parent / "releases" / fingerprint)
    say(
        f"healthy handoff with same six containers for {duration}s; extracted bundle verified"
    )


def qualify_operator(fingerprint, migrations, files, identity, *, renewal_only=False):
    say("G: real tty, incorrect input, EOF, interrupt and no controlling tty")
    for mode, expected in (("wrong", 1), ("eof", 1), ("interrupt", 130), ("no-tty", 1)):
        assert operator("deploy", fingerprint, 1, mode=mode)[0] == expected
        assert not PLAN.exists() and not ids()

    say("A/D: initial migration, failed smoke and expiry of the original evidence")
    setting("ttl", "35")
    assert operator("deploy", fingerprint, 2)[0] == 1
    original = state("deploying")["backup"]
    assert set(schema_rows()) == set(migrations) and not port_open()
    deadline = datetime.fromisoformat(original["expires_at"]).timestamp()
    time.sleep(max(0, deadline - time.time() + 0.2))
    setting("smoke", "pass")
    op = LAB / original["database_point"]
    moved = op.with_suffix(".offline")
    op.rename(moved)
    try:
        assert operator("resume", fingerprint)[0] == 1
    finally:
        moved.rename(op)
    for mode in ("ineligible", "replacement"):
        setting("revalidation", mode)
        assert operator("resume", fingerprint)[0] == 1
        assert state("deploying")["backup"] == original
    setting("revalidation")
    data = op.read_bytes()
    op.write_bytes(b"tampered")
    assert operator("resume", fingerprint)[0] == 1
    op.write_bytes(data)
    assert operator("resume", fingerprint, mode="refuse-revalidation")[0] == 1
    assert "backup_revalidations" not in state("deploying")
    assert operator("cancel", fingerprint)[0] == 1
    assert operator("resume", fingerprint)[0] == 0
    current = state("completed")
    assert current["backup"] == original and len(current["backup_revalidations"]) == 1

    say("H/J: maintain the verified bundle and supervision for more than 75s")
    supervised(fingerprint, duration=85)
    if renewal_only:
        return
    setting("installed", "yes")
    setting("ttl")

    say("B/E: no new migrations, smoke failure, changed data, then successful resume")
    HOST["sql"]("INSERT INTO auth_group(name) VALUES ('rv6-preserved')", "clarus_local")
    initial_schema = schema_rows()
    setting("smoke")
    assert operator("deploy", fingerprint, 3)[0] == 1
    first = state("deploying")
    assert (
        not first["migration_attempted"]
        and first["runtime_started"]
        and not port_open()
    )
    setting("generation", "authorized runtime traffic")
    setting("smoke", "pass")
    assert operator("resume", fingerprint)[0] == 0
    supervised(fingerprint)
    assert schema_rows() == initial_schema
    assert (
        HOST["sql"](
            "SELECT count(*) FROM auth_group WHERE name='rv6-preserved'", "clarus_local"
        )
        == "1"
    )

    say("C: terminal lost during real smoke and resumption of the same release")
    setting("smoke", "interrupt")
    in_smoke = LAB / "in-smoke"
    # Python replaces 130 with 120 when its last output has no terminal left.
    code, _ = operator("deploy", fingerprint, 4, hangup=in_smoke.exists)
    assert code in {120, 130}
    assert "ingress" not in ids()
    assert state("deploying")["target"]["manifest_sha256"] == fingerprint
    assert not port_open()
    setting("smoke", "pass")
    assert operator("resume", fingerprint)[0] == 0
    supervised(fingerprint)

    say(
        "I: Docker unavailable after confirmation leaves UNKNOWN and prohibits migration"
    )
    daemon_pid = int(show("MainPID", "docker.service"))
    try:
        assert (
            operator(
                "deploy",
                fingerprint,
                5,
                on_prompt=lambda _: os.kill(daemon_pid, signal.SIGSTOP),
            )[0]
            == 1
        )
        assert state("stopping")["stop"] == "UNKNOWN"
    finally:
        os.kill(daemon_pid, signal.SIGCONT)
    assert schema_rows() == initial_schema
    say(
        "G/I: wrong then correct cancel, and incomplete shutdown with an actual one-off"
    )
    assert operator("cancel", fingerprint, mode="wrong")[0] == 1
    assert operator("cancel", fingerprint)[0] == 0
    until(
        lambda: show("ActiveState") == "active" and HOST["healthy"](),
        120,
        "cancel restored supervision",
    )
    sh(
        "docker",
        "run",
        "-d",
        "--name",
        "rv6-ongoing",
        "--network",
        "none",
        "--label",
        "com.docker.compose.project=clarus",
        "--label",
        "com.docker.compose.service=migrate",
        "--entrypoint",
        "sleep",
        HOST["PG"],
        "90",
    )
    try:
        assert operator("deploy", fingerprint, 6)[0] == 1
        assert (
            state("stopping")["stop"] == "incomplete"
            and schema_rows() == initial_schema
        )
    finally:
        sh("docker", "rm", "-f", "rv6-ongoing")
    assert operator("cancel", fingerprint)[0] == 0
    until(
        lambda: show("ActiveState") == "active" and HOST["healthy"](),
        120,
        "cancel resumed",
    )

    say("I: real database and image divergence")
    HOST["sql"](
        "INSERT INTO django_migrations(app,name,applied) VALUES ('foreignapp','0001_example',now())",
        "clarus_local",
    )
    try:
        code, text = operator("deploy", fingerprint, 7)
        assert code == 1 and "migration graph diverges" in text
    finally:
        HOST["sql"](
            "DELETE FROM django_migrations WHERE app='foreignapp'", "clarus_local"
        )
    wrong = dict(migrations)
    first_name = sorted(wrong)[0]
    wrong[first_name] = dict(wrong[first_name], sha256="0" * 64)
    malformed = LAB / "bad-release"
    hash_wrong = runpy.run_path(str(ROOT / "tools/ci/release.py"))["write_release"](
        files, wrong, identity, malformed
    )
    code, text = operator("deploy", hash_wrong, 8, release=malformed)
    assert code == 1 and "image migration bytes differ" in text


def contention():
    say("F: real stop remains pending while another operation owns the lock")
    before = ids()
    with HOST["holding_lock"]():
        stopping = subprocess.Popen(["systemctl", "stop", UNIT])
        until(lambda: show("ActiveState") == "deactivating", 20, "pending stop")
        time.sleep(6)
        assert stopping.poll() is None and ids() == before and port_open()
    assert stopping.wait(timeout=120) == 0
    assert not ids() and not port_open() and show("ActiveState") == "inactive"

    HOST["start"]()
    say("F: real late lock release after at least one full 240s startup timeout")
    HOST["kill"]("api")
    until(lambda: show("SubState") == "auto-restart", 90, "supervisor retry")
    began = time.monotonic()
    with HOST["holding_lock"]():
        until(
            lambda: (
                "start refused, another operation holds the lock" in HOST["journal"]()
            ),
            340,
            "startup contention timeout",
        )
        assert time.monotonic() - began > 240
        assert not port_open() and not ids()
    elapsed = time.monotonic() - began
    until(
        lambda: show("ActiveState") == "active" and HOST["healthy"](),
        180,
        "automatic late recovery",
    )
    assert len(ids()) == 6 and port_open()
    say(f"automatically recovered after {elapsed:.1f}s of contention")


def main():
    isolated = (
        os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
        or Path("/.dockerenv").exists()
    )
    if os.getuid() or not isolated or out("docker", "ps", "-q"):
        raise SystemExit("requires root on an idle disposable host")
    image = sys.argv[1]
    mode = sys.argv[2] if len(sys.argv) > 2 else "all"
    if mode == "contention":
        HOST["setup"](image)
        HOST["prepare_database"]()
        HOST["start"]()
        contention()
    else:
        args = setup(image)
        qualify_operator(*args, renewal_only=mode == "renewal")
        if mode == "all":
            contention()
    journal = out("journalctl", "-o", "cat", "--no-pager")
    for value in HOST["lab_secrets"]().values():
        assert value not in journal
    say("synthetic credentials absent from the journal")


if __name__ == "__main__":
    main()
