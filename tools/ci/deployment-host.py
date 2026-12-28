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
INTERRUPT_HANDOFF = """\
import os, runpy, signal, subprocess, sys
script, method, hook = sys.argv[1:4]
sys.argv = [script, *sys.argv[4:]]
sys.path.insert(0, os.path.dirname(script))
def interrupt(frame, event, arg):
    if (
        (event == "call" and frame.f_code.co_name == method and frame.f_code.co_filename.endswith("/deploy/host.py"))
        or (event == "return" and frame.f_code.co_name == "write"
            and frame.f_code.co_filename.endswith("/deploy/deployment.py")
            and method == "phase:" + frame.f_locals["plan"]["phase"])
    ):
        sys.setprofile(None)
        if hook:
            subprocess.run([hook], check=True)
        else:
            os.kill(os.getpid(), signal.SIGHUP)
sys.setprofile(interrupt)
runpy.run_path(script, run_name="__main__")
"""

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
    mode = setting("smoke")
    if mode in ("interrupt", "refuse-after-probe"):
        (root / "in-smoke").touch()
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline and not (root / "refuse-smoke").exists():
            time.sleep(0.02)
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
    interruptions=(),
    handoff_cut=None,
    checkpoint_hook=None,
    owner_authorized=True,
    owner_payload=None,
    on_smoke=None,
):
    entry = str(OPS / "deploy/deployment.py")
    args = [
        "/usr/bin/python3",
        entry,
        action,
        str(release),
        "--manifest-sha256",
        fingerprint,
    ]
    if handoff_cut:
        args[1:2] = [
            "-c",
            INTERRUPT_HANDOFF,
            entry,
            handoff_cut,
            str(checkpoint_hook or ""),
        ]
    if operation is not None:
        args += ["--operation", f"{operation:032x}"]
    environment = HOST["lab_env"]()
    secret = HOST["lab_secrets"]()["owner"]
    owner = (
        json.dumps({"environment": "staging", "owner": secret}).encode()
        if owner_authorized
        else b""
    )
    if owner_payload is not None:
        owner = owner_payload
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
        remaining = list(interruptions)
        try:
            deadline = time.monotonic() + 450
            while True:
                if on_smoke and (LAB / "in-smoke").exists():
                    on_smoke()
                    on_smoke = None
                if remaining and remaining[0]():
                    remaining.pop(0)
                    os.write(terminal, b"\x03")
                if hangup and hangup():
                    # Losing the session closes the terminal for real. A shell
                    # may forward a second SIGHUP while the cleanup runs.
                    os.close(terminal)
                    terminal = None
                    time.sleep(0.2)
                    os.killpg(pid, signal.SIGHUP)
                    break
                assert time.monotonic() < deadline, "operator timed out"
                if not select.select([terminal], [], [], 0.01 if remaining else 0.2)[0]:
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
            assert not remaining, "an interruption checkpoint was never reached"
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


def closing_ingress():
    for process in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            arguments = process.read_bytes().split(b"\0")
        except OSError:
            continue
        if arguments[-3:] == [b"stop", b"ingress", b""]:
            return True
    return False


def qualify_ingress_interruptions(fingerprint):
    # Both terminal interrupts go to the foreground process group. A stopped
    # Caddy process keeps the real Compose shutdown observable until its grace
    # period expires; the Docker daemon, containers and commands are unmodified.
    smoke = LAB / "in-smoke"
    refusal = LAB / "refuse-smoke"
    for mode, operation in (("interrupt", 101), ("fail", 102)):
        smoke.unlink(missing_ok=True)
        refusal.unlink(missing_ok=True)
        setting("smoke", mode)

        def stall_caddy():
            identifier = ids()["ingress"]
            pid = int(out("docker", "inspect", "-f", "{{.State.Pid}}", identifier))
            os.kill(pid, signal.SIGSTOP)

        def interrupt_smoke():
            if smoke.exists():
                stall_caddy()
                return True
            return False

        def interrupt_refused_cleanup():
            if smoke.exists() and not refusal.exists():
                stall_caddy()
                refusal.touch()
            return closing_ingress()

        if mode == "fail":
            setting("smoke", "refuse-after-probe")

        signals = (
            (interrupt_smoke, closing_ingress)
            if mode == "interrupt"
            else (interrupt_refused_cleanup,)
        )
        assert operator("deploy", fingerprint, operation, interruptions=signals)[0] == (
            130 if mode == "interrupt" else 1
        )
        plan = state("deploying")
        assert plan["ingress_stop"] == "stopped"
        assert "ingress" not in ids() and not port_open()
        setting("smoke", "pass")
        assert operator("resume", fingerprint)[0] == 0
        supervised(fingerprint)
        say(f"real terminal interruption during ingress shutdown ({mode}): closed")


def qualify_handoff_interruptions(fingerprint):
    setting("smoke", "pass")
    for method, operation in (("supervise", 103), ("wait_supervision", 104)):
        assert operator("deploy", fingerprint, operation, handoff_cut=method)[0] == 130
        pending = state("handoff")
        assert pending["target"] == pending["active"] and pending["handoff"]
        before = ids()
        applied = schema_rows()
        assert operator("cancel", fingerprint, owner_authorized=False)[0] == 1
        assert operator("deploy", fingerprint, 105, owner_authorized=False)[0] == 1
        assert operator("resume", fingerprint, owner_authorized=False)[0] == 0
        after = state("completed")
        assert ids() == before and schema_rows() == applied
        assert after["backup"] == pending["backup"]
        assert after["operation"] == pending["operation"]
        assert after["handoff"] == pending["handoff"]
        assert show("InvocationID") == after["supervision"]
        supervised(fingerprint)
        sealed = PLAN.read_bytes()
        assert operator("resume", fingerprint, owner_authorized=False)[0] == 0
        assert PLAN.read_bytes() == sealed and ids() == before
        say(
            f"handoff resumed after {method} with identical six containers and no owner channel"
        )


QUEUE_CHECK = """
import json, os, redis, sys
connection = redis.Redis.from_url(
    os.environ["CELERY_BROKER_URL"], ssl_ca_certs="/run/clarus/valkey-ca.pem",
    ssl_cert_reqs="required", ssl_check_hostname=True, socket_timeout=3,
)
key = "clarus:broker:rv8-held"
payload = '{"task":"synthetic-held","id":"rv8-queue-proof"}'
if sys.argv[1] == "seed":
    assert connection.lpush(key, payload) == 1
else:
    assert connection.llen(key) == 1
    delivery = connection.rpop(key)
    assert delivery == payload.encode()
    assert connection.rpush(key, delivery) == 1
print(json.dumps({"count": connection.llen(key), "payload": payload}))
"""
LINKS_SEED = """
from apps.accounts.models import User
from apps.assistants.models import Assistant
from apps.conversations.models import Conversation, Message
from apps.institutions.models import Institution
institution = Institution.objects.create(slug="rv8-handoff", name="RV8 synthetic")
user = User.objects.create_user("rv8@example.invalid", institution=institution, role="member")
assistant = Assistant.objects.create(institution=institution, name="RV8 assistant")
conversation = Conversation.objects.create(institution=institution, user=user, assistant=assistant)
Message.objects.create(conversation=conversation, role="user", content="Synthetic handoff witness")
"""


def schema_ledger():
    return HOST["sql"](
        "SELECT json_agg(d ORDER BY id) FROM django_migrations d", "clarus_local"
    )


def linked_rows():
    return HOST["sql"](
        """SELECT json_build_array(i.id, a.id, u.id, c.id, c.public_id, m.id, m.content)
           FROM institutions_institution i
           JOIN assistants_assistant a ON a.institution_id=i.id
           JOIN accounts_user u ON u.institution_id=i.id
           JOIN conversations_conversation c ON c.institution_id=i.id AND c.assistant_id=a.id AND c.user_id=u.id
           JOIN conversations_message m ON m.conversation_id=c.id
           WHERE i.slug='rv8-handoff'""",
        "clarus_local",
    )


def queue_witness(mode):
    return json.loads(
        out("docker", "exec", ids()["worker"], "python", "-c", QUEUE_CHECK, mode)
    )


def pending_handoff(fingerprint):
    setting("smoke", "pass")
    assert operator("deploy", fingerprint, 8101, handoff_cut="supervise")[0] == 130
    saved = state("handoff")
    assert len(ids()) == 6 and port_open() and show("ActiveState") != "active"
    return saved


def assert_phase_guard():
    before = ids()
    sealed = PLAN.read_bytes()
    gate = sh(OPS / "systemd/check-phase", check=False)
    assert gate.returncode == 1 and "Automatic start refused" in gate.stdout, (
        "RV8-02 ordinary check-phase allowed a sealed handoff",
        gate.returncode,
        gate.stdout,
    )
    result = sh(OPS / "systemd/stack", "start", env=HOST["lab_env"](), check=False)
    assert result.returncode == 78, "RV8-02 ordinary start admitted a pending handoff"
    assert ids() == before and PLAN.read_bytes() == sealed
    say("RV8-02 ordinary start refused a pending handoff")


def assert_adoption_guard():
    until(lambda: "api" not in ids(), 20, "Docker observes the killed API")
    before = ids()
    sealed = PLAN.read_bytes()
    assert "api" not in before and before
    result = sh("systemctl", "start", UNIT, check=False)
    if result.returncode == 0 and show("ActiveState") == "active":
        assert ids().keys() == set(HOST["SERVICES"]) and ids()["api"]
        say("RV8-02 unit actually started six services without the adoption record")
    assert result.returncode and show("ExecMainStatus") == "78", (
        "RV8-02 systemd started a pending handoff without adoption"
    )
    assert (
        show("ActiveState") != "active"
        and ids() == before
        and PLAN.read_bytes() == sealed
    )
    say("RV8-02 systemd refused to rebuild a pending handoff without authorization")


def qualify_unverified_ingress(fingerprint):
    setting("smoke", "interrupt")
    setting("in-smoke")
    setting("refuse-smoke")
    daemon = int(show("MainPID", "docker.service"))

    def interrupt():
        if (LAB / "in-smoke").exists():
            assert port_open() and "ingress" in ids()
            os.kill(daemon, signal.SIGSTOP)
            return True
        return False

    try:
        code, transcript = operator(
            "deploy", fingerprint, 8102, interruptions=(interrupt,)
        )
        assert state("deploying")["ingress_stop"] == "UNKNOWN"
        assert (
            code == 1
            and "ingress shutdown UNKNOWN; inspect before resuming" in transcript
        ), "RV8-02 unproved ingress closure was not refused"
    finally:
        os.kill(daemon, signal.SIGCONT)
    say("RV8-02 ingress closure UNKNOWN was refused with explicit operator guidance")


def recover_and_check(fingerprint, before):
    assert operator("recover-handoff", fingerprint, handoff_cut="migrate")[0] == 0
    current = state("completed")
    for key in (
        "identity",
        "target",
        "active",
        "backup",
        "operation",
        "origin_schema",
        "queue",
    ):
        assert current[key] == before["plan"][key], key
    assert current["handoff"] != before["plan"]["handoff"]
    assert current["supervision"] == show("InvocationID") and port_open()
    assert schema_ledger() == before["schema"]
    assert linked_rows() == before["links"]
    assert queue_witness("read") == before["queue"]
    supervised(fingerprint)
    sealed, running = PLAN.read_bytes(), ids()
    assert operator("recover-handoff", fingerprint, owner_authorized=False)[0] == 0
    assert PLAN.read_bytes() == sealed and ids() == running
    say(
        "RV8-01 same release and backup, exact ledger and linked rows, AOF payload intact; repeat is read-only"
    )


def recovery_fixture(fingerprint):
    plan = pending_handoff(fingerprint)
    sh(
        "docker",
        "exec",
        ids()["api"],
        "python",
        "manage.py",
        "shell",
        "-v",
        "0",
        "-c",
        LINKS_SEED,
    )
    links = linked_rows()
    assert json.loads(links)[-1] == "Synthetic handoff witness"
    return {
        "plan": plan,
        "schema": schema_ledger(),
        "links": links,
        "queue": queue_witness("seed"),
    }


def recovery_refusals(fingerprint):
    env = Path("/etc/clarus/stack.env")
    original = env.read_bytes()
    sealed = PLAN.read_bytes()
    with HOST["holding_lock"]():
        code, transcript = operator("recover-handoff", fingerprint)
        assert code == 1 and "another operation holds the lock" in transcript
        assert PLAN.read_bytes() == sealed
    try:
        env.write_bytes(
            original.replace(b"PUBLIC_HOST=clarus.test", b"PUBLIC_HOST=other.test")
        )
        code, transcript = operator("recover-handoff", fingerprint)
        assert code == 1 and "configuration or target changed" in transcript
        assert PLAN.read_bytes() == sealed
    finally:
        env.write_bytes(original)
    daemon = int(show("MainPID", "docker.service"))
    freeze = LAB / "freeze-docker-before-stop"
    freeze.write_text(f"#!/bin/sh\nkill -STOP {daemon}\n")
    freeze.chmod(0o700)
    try:
        code, transcript = operator(
            "recover-handoff",
            fingerprint,
            handoff_cut="stop",
            checkpoint_hook=freeze,
        )
        assert code == 1 and "services or ingress stop: UNKNOWN" in transcript
        assert state("handoff")["stop"] == "UNKNOWN"
    finally:
        os.kill(daemon, signal.SIGCONT)
        freeze.unlink()
    sql = HOST["sql"]
    row = "app='rv8_synthetic' and name='0001_unknown'"
    sql(
        "INSERT INTO django_migrations(app,name,applied) VALUES ('rv8_synthetic','0001_unknown',now())",
        "clarus_local",
    )
    try:
        code, transcript = operator("recover-handoff", fingerprint)
        assert code == 1 and "migration graph diverges" in transcript
        assert state("handoff")["stop"] == "stopped" and not ids() and not port_open()
    finally:
        sql("DELETE FROM django_migrations WHERE " + row, "clarus_local")


def qualify_owner_refusals(fingerprint):
    sealed, running = PLAN.read_bytes(), ids()
    for payload in (
        b"",
        b'{"environment":"production","owner":"synthetic"}',
        b'{"environment":"staging","owner":"invalid-synthetic-credential"}',
    ):
        code, _ = operator("recover-handoff", fingerprint, owner_payload=payload)
        assert code == 1 and PLAN.read_bytes() == sealed and ids() == running
        assert port_open() and not Path("/run/clarus-maintenance").exists()
    code, transcript = operator("repair-handoff-grants", fingerprint)
    assert code == 1 and "stopped recovery" in transcript
    assert PLAN.read_bytes() == sealed and ids() == running and port_open()
    say("RV9-01 unavailable owner leaves all six containers, ports and plan intact")


def qualify_handoff_grant_repair(fingerprint, before):
    sql = HOST["sql"]
    sql("GRANT DELETE ON conversations_message TO clarus_app", "clarus_local")
    code, transcript = operator("recover-handoff", fingerprint)
    assert code == 1 and "owner operation failed" in transcript
    stopped = state("handoff")
    assert stopped["step"] == "handoff-recovery" and stopped["stop"] == "stopped"
    assert stopped["handoff"] == {} and not ids() and not port_open()
    sealed = PLAN.read_bytes()
    with HOST["holding_lock"]():
        code, transcript = operator("repair-handoff-grants", fingerprint)
        assert code == 1 and "another operation holds the lock" in transcript
    code, transcript = operator("repair-handoff-grants", fingerprint, mode="wrong")
    assert code == 1 and "confirmation refused" in transcript
    assert (
        sql(
            "SELECT has_table_privilege('clarus_app','conversations_message','DELETE')",
            "clarus_local",
        )
        == "t"
    )
    sql("ALTER ROLE clarus_app CREATEDB")
    try:
        code, transcript = operator("repair-handoff-grants", fingerprint)
        assert code == 1 and "owner operation failed" in transcript
        assert (
            sql("SELECT rolcreatedb FROM pg_roles WHERE rolname = 'clarus_app'") == "t"
        )
    finally:
        sql("ALTER ROLE clarus_app NOCREATEDB")
    assert operator("repair-handoff-grants", fingerprint)[0] == 0
    assert PLAN.read_bytes() == sealed and not ids() and not port_open()
    assert (
        sql(
            "SELECT has_table_privilege('clarus_app','conversations_message','DELETE')",
            "clarus_local",
        )
        == "f"
    )
    assert schema_ledger() == before["schema"] and linked_rows() == before["links"]
    say(
        "RV9-02 explicit owner ACL repair preserved the stopped plan and persisted data"
    )


def qualify_recovery(fingerprint, mode):
    before = recovery_fixture(fingerprint)
    if mode == "prepare-boot":
        (LAB / "recovery-fixture.json").write_bytes(artifact.json_bytes(before))
        sh("systemctl", "enable", UNIT)
        return
    if mode == "recover-api":
        qualify_owner_refusals(fingerprint)
        assert_phase_guard()
        HOST["kill"]("api")
        assert_adoption_guard()
        recovery_refusals(fingerprint)
        qualify_handoff_grant_repair(fingerprint, before)
    else:
        sh("systemctl", "restart", "docker.service")
        HOST["wait_database"]()
        assert not ids() and not port_open() and show("ActiveState") != "active"
    recover_and_check(fingerprint, before)


def finish_boot_recovery():
    before = json.loads((LAB / "recovery-fixture.json").read_bytes())
    # A disposable host reboot shares the physical kernel but loses /run.
    assert not HOST["RUN"].joinpath("live").exists()
    assert not ids() and not port_open()
    HOST["wait_database"]()
    until(lambda: show("ExecMainStatus") == "78", 60, "handoff refusal on boot")
    assert show("ActiveState") != "active" and state("handoff") == before["plan"]
    recover_and_check(before["plan"]["target"]["manifest_sha256"], before)


def qualify_docker_restart_in_smoke(fingerprint):
    setting("smoke", "refuse-after-probe")
    setting("in-smoke")
    setting("refuse-smoke")
    before = {}

    def restart_docker():
        before.update(state("deploying"))
        assert before["step"] == "ingress" and len(ids()) == 6 and port_open()
        assert show("ActiveState") != "active"
        sh("systemctl", "restart", "docker.service")
        HOST["wait_database"]()
        assert not ids() and not port_open()
        setting("refuse-smoke", "yes")

    assert operator("deploy", fingerprint, 8103, on_smoke=restart_docker)[0] == 1
    failed = state("deploying")
    assert failed["ingress_stop"] == "stopped" and not port_open()
    assert show("ActiveState") != "active" and not ids()
    assert (
        before
        and failed["target"] == before["target"]
        and failed["backup"] == before["backup"]
    )
    setting("smoke", "pass")
    assert operator("resume", fingerprint)[0] == 0
    assert state("completed")["target"] == before["target"]
    supervised(fingerprint)
    say(
        "RV8-04 real Docker restart during smoke; ingress proved closed and the original release was resumed"
    )


def supervised(fingerprint, *, duration=0, release=RELEASE):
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
    manifest, files = artifact.read_release(release, fingerprint)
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
    if os.getuid() or not isolated:
        raise SystemExit("requires root on an idle disposable host")
    HOST["isolate"]()
    image = sys.argv[1]
    mode = sys.argv[2] if len(sys.argv) > 2 else "all"
    if mode == "finish-boot":
        finish_boot_recovery()
        return
    if out("docker", "ps", "-q"):
        raise SystemExit("requires root on an idle disposable host")
    if mode in {"interruptions", "handoff-interruptions", "ingress-interruptions"}:
        fingerprint, *_ = setup(image)
        if mode != "handoff-interruptions":
            qualify_ingress_interruptions(fingerprint)
        if mode != "ingress-interruptions":
            qualify_handoff_interruptions(fingerprint)
        if mode == "interruptions":
            qualify_docker_restart_in_smoke(fingerprint)
    elif mode in {"recover-api", "recover-docker", "prepare-boot"}:
        fingerprint, *_ = setup(image)
        qualify_recovery(fingerprint, mode)
    elif mode in {"guard-phase", "guard-unit", "guard-ingress", "smoke-restart"}:
        fingerprint, *_ = setup(image)
        if mode == "guard-ingress":
            qualify_unverified_ingress(fingerprint)
        elif mode == "smoke-restart":
            qualify_docker_restart_in_smoke(fingerprint)
        else:
            pending_handoff(fingerprint)
            if mode == "guard-unit":
                HOST["kill"]("api")
                assert_adoption_guard()
            else:
                assert_phase_guard()
    elif mode == "contention":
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
    try:
        main()
    except Exception:
        print(HOST["evidence"](), file=sys.stderr)
        raise
