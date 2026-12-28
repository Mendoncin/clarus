"""Run the shipped host entry points and the real unit on a disposable host.

Everything in ops/ is installed at its production path and driven by systemd and
a real Docker daemon. Only the external services are simulated: the EBS mount
command, SSM (Moto over TLS), PostgreSQL and the CloudWatch log driver. This
takes over Docker, ports 80/443 and /srv/clarus, so it refuses any other host.
"""

import json
import os
import re
import runpy
import secrets
import shutil
import signal
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OPS = Path("/opt/clarus-ops")
LAB = Path("/var/lib/clarus-lab")
RUN = Path("/run/clarus")
PLAN = Path("/srv/clarus/deploy/plan.json")
DROPIN = Path("/etc/systemd/system/clarus-stack.service.d/lab.conf")
UNIT = "clarus-stack.service"
PG = "pgvector/pgvector:pg18@sha256:2358fcba361ed2233a5ed81b5fe4ca779ccb304120ce531a3bf51c0ed7e2bc11"
SERVICES = ("ingress", "api", "reconciler", "worker", "cache", "broker")
NAMES = ("django", "openai", "app", "producer", "worker", "throttle")
SSM = "aws.clarus.internal"
NETWORK = Path("/run/netns/clarus-lab")


def sh(*cmd, check=True, timeout=600, **kw):
    result = subprocess.run(
        [str(c) for c in cmd],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=timeout,
        **kw,
    )
    if check and result.returncode:
        raise AssertionError(
            f"{cmd[:4]} exited {result.returncode}:\n{result.stdout[-3000:]}"
        )
    return result


def out(*cmd, **kw):
    return sh(*cmd, **kw).stdout.strip()


def until(condition, limit, what):
    started = time.monotonic()
    while time.monotonic() - started < limit:
        if condition():
            return time.monotonic() - started
        time.sleep(0.5)
    raise AssertionError(f"timed out after {limit} s: {what}\n{journal()[-3000:]}")


def say(message):
    print(f"{time.strftime('%H:%M:%S')} {message}", flush=True)


def restart_docker():
    """Restart for the laboratory setup, outside the limit of 3 starts in 60 s."""
    sh("systemctl", "reset-failed", "docker.service")
    result = sh("systemctl", "restart", "docker.service", check=False)
    if result.returncode:
        # fmt: off
        state = out("systemctl", "show", "-p", "Result,ActiveState,SubState,ExecMainStatus,NRestarts",
                    "docker.service", check=False)
        log = out("journalctl", "-u", "docker.service", "-o", "short-iso", "--no-pager", "-n", "40", check=False)
        # fmt: on
        raise AssertionError(
            f"docker.service did not restart:\n{result.stdout}\n{state}\n{log}"
        )


def isolate():
    """Run this same command again in the laboratory's private network."""
    if NETWORK.exists() and os.path.samefile("/proc/self/ns/net", NETWORK):
        return
    script = str(ROOT / "tools/ci/lab-network.sh")
    os.execv("/bin/bash", ["bash", script, sys.executable, "-B", *sys.argv])


def listeners():
    return out("ss", "-H", "-ltnp", "sport = :80 or sport = :443", check=False)


def evidence():
    return f"{journal()}\nlisteners on 80/443: {listeners() or 'none'}"


# --- fixtures -----------------------------------------------------------------


def lab_env():
    lines = Path("/etc/clarus/stack.env").read_text().splitlines()
    return os.environ | dict(line.split("=", 1) for line in lines)


def install_sources():
    shutil.rmtree(OPS, ignore_errors=True)
    shutil.copytree(ROOT / "ops", OPS, ignore=shutil.ignore_patterns("__pycache__"))
    for name in ("grants.sql", "defaults.sql"):
        shutil.copy(ROOT / "deploy/postgres" / name, OPS / "postgres")
    model, count = re.subn(
        r"driver: awslogs\n  options:\n    awslogs-region:.*\n    awslogs-group:.*\n",
        "driver: local\n",
        (OPS / "compose.yaml").read_text(),
    )
    assert count == 3 and "awslogs" not in model
    (OPS / "compose.yaml").write_text(model)


SEED = """
import json, sys, threading, time, boto3
from botocore.config import Config
from moto.server import ThreadedMotoServer
import ssl
from werkzeug.serving import make_server
from moto.moto_server.werkzeug_app import DomainDispatcherApplication, create_backend_app
app = DomainDispatcherApplication(create_backend_app)
server = make_server("0.0.0.0", 443, app, threaded=True, ssl_context=("/lab/ca.pem", "/lab/server.key"))
local = make_server("127.0.0.1", 8081, app, threaded=True)
threading.Thread(target=local.serve_forever, daemon=True).start()
ssm = boto3.client("ssm", endpoint_url="http://127.0.0.1:8081", region_name="sa-east-1",
                   aws_access_key_id="x", aws_secret_access_key="x")
for name, value in json.load(open("/lab/parameters.json")).items():
    ssm.put_parameter(Name="/clarus/staging/runtime/" + name, Value=value, Type="SecureString")
print("seeded", flush=True)
server.serve_forever()
"""


def start_ssm(values):
    (LAB / "aws/parameters.json").write_text(json.dumps(values))
    sh("docker", "rm", "-f", "lab-aws", check=False)
    # fmt: off
    sh("docker", "run", "-d", "--name", "lab-aws", "--restart", "always",
       "--network", "clarus_aws", "--network-alias", SSM, "--user", "0:0",
       "-v", f"{LAB}/aws:/lab:ro", "--entrypoint", "python",
       "clarus-moto:lab", "/lab/seed.py")
    # fmt: on
    until(lambda: "seeded" in out("docker", "logs", "lab-aws"), 40, "simulated SSM")


def start_database(owner, app):
    labels = ["--label", "com.docker.compose.project=clarus"]
    labels += ["--label", "com.docker.compose.network=maintenance"]
    sh("docker", "network", "create", *labels, "clarus_maintenance")
    # fmt: off
    sh("docker", "create", "--name", "lab-db", "--restart", "always",
       "--network", "clarus_aws", "--network-alias", "db",
       "-e", "POSTGRES_HOST_AUTH_METHOD=scram-sha-256", "-e", "POSTGRES_PASSWORD=" + secrets.token_hex(16),
       PG, "sh", "-ec",
       'echo "trusted = true" >> "$(pg_config --sharedir)/extension/vector.control"; '
       "chown postgres /tmp/server.key; chmod 600 /tmp/server.key; exec docker-entrypoint.sh postgres "
       "-c ssl=on -c ssl_cert_file=/tmp/ca.pem -c ssl_key_file=/tmp/server.key")
    # fmt: on
    sh("docker", "network", "connect", "--alias", "db", "clarus_maintenance", "lab-db")
    for source in (LAB / "aws/ca.pem", LAB / "aws/server.key"):
        sh("docker", "cp", source, "lab-db:/tmp/")
    for name in ("bootstrap", "bootstrap.sql", "defaults.sql"):
        sh("docker", "cp", OPS / "postgres" / name, "lab-db:/tmp/")
    sh("docker", "start", "lab-db")
    wait_database()
    admin = secrets.token_hex(24)
    sql(
        f"""CREATE ROLE clarus_admin LOGIN CREATEDB CREATEROLE PASSWORD '{admin}';
        CREATE DATABASE clarus_local OWNER clarus_admin;
        ALTER DATABASE postgres OWNER TO clarus_admin;
        ALTER DATABASE template1 OWNER TO clarus_admin;
        CREATE ROLE v_owner PASSWORD '{owner}'; CREATE ROLE v_app PASSWORD '{app}';"""
    )
    verifier = "SELECT rolpassword FROM pg_authid WHERE rolname='v_%s'"
    # fmt: off
    sh("docker", "exec", "-e", "CLARUS_OWNER_SCRAM=" + sql(verifier % "owner"),
       "-e", "CLARUS_APP_SCRAM=" + sql(verifier % "app"), "lab-db", "sh", "-ec",
       "umask 077; echo '*:*:*:clarus_admin:" + admin + "' > /tmp/pass; "
       "export PGPASSFILE=/tmp/pass PGHOST=db PGSSLROOTCERT=/tmp/ca.pem; "
       "PGHOSTADDR=$(getent ahostsv4 db | awk 'NR==1{print $1}') /tmp/bootstrap")
    # fmt: on


def sql(text, database="postgres"):
    # fmt: off
    return out("docker", "exec", "-i", "lab-db", "psql", "-X", "-q", "-At", "-v", "ON_ERROR_STOP=1",
               "-U", "postgres", "-d", database, input=text)
    # fmt: on


def wait_database():
    probe = (
        "docker",
        "exec",
        "lab-db",
        "pg_isready",
        "-q",
        "-h",
        "db",
        "-U",
        "postgres",
    )
    until(lambda: sh(*probe, check=False).returncode == 0, 60, "database")


def install_imds_filter(path):
    shell, body = (
        (ROOT / "infra/modules/host/imds-filter.sh").read_text().split("\n", 1)
    )
    path.write_text(
        f"#!/usr/bin/env -S nsenter --net={NETWORK} {shell.removeprefix('#!')}\n{body}"
    )
    path.chmod(0o755)


def setup(image, *, extend_image=True):
    if occupied := listeners():
        raise SystemExit(f"ports 80/443 are already in use:\n{occupied}")
    for folder in (LAB, LAB / "aws", Path("/etc/clarus"), Path("/srv/clarus")):
        folder.mkdir(parents=True, exist_ok=True)
    # Local digests, without a registry or a push, need the containerd store.
    config = Path("/etc/docker/daemon.json")
    current = json.loads(config.read_text()) if config.exists() else {}
    if not current.get("features", {}).get("containerd-snapshotter"):
        sh("docker", "save", "-o", LAB / "image.tar", image)
        current.setdefault("features", {})["containerd-snapshotter"] = True
        config.parent.mkdir(exist_ok=True)
        config.write_text(json.dumps(current))
        restart_docker()
        sh("docker", "load", "-i", LAB / "image.tar")
        (LAB / "image.tar").unlink()
    if sh("mountpoint", "-q", "/srv/clarus", check=False).returncode:
        sh("mount", "-t", "tmpfs", "-o", "mode=755", "tmpfs", "/srv/clarus")
    install_sources()
    mount = Path("/usr/local/sbin/clarus-mount-data")
    mount.write_text(
        f"#!/bin/sh\necho mount >> {LAB}/mounts\n"
        f"test ! -e {LAB}/refuse-volume && mountpoint -q /srv/clarus\n"
    )
    # The approved filter, applied in the network where this Docker runs.
    install_imds_filter(Path("/usr/local/sbin/clarus-imds-filter"))
    mount.chmod(0o755)
    units = Path("/etc/systemd/system")
    shutil.copy(ROOT / "infra/modules/host/clarus-data.service", units)
    # The Docker drop-in is the approved one, read from its only source.
    host = (ROOT / "infra/modules/host/main.tf").read_text()
    dropin = re.search(
        r'docker\.service\.d/clarus\.conf"\n.*\n\s+content\s+= (".*")\n', host
    )
    (units / "docker.service.d").mkdir(exist_ok=True)
    (units / "docker.service.d/clarus.conf").write_text(json.loads(dropin[1]))
    shutil.copy(OPS / "systemd" / UNIT, units)
    sh("systemctl", "daemon-reload")
    restart_docker()

    # fmt: off
    sh("openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=lab",
       "-addext", f"subjectAltName=DNS:db,DNS:{SSM}",
       "-out", LAB / "aws/ca.pem", "-keyout", LAB / "aws/server.key")
    # fmt: on
    (LAB / "aws/ca.pem").chmod(0o644)
    (LAB / "aws/seed.py").write_text(SEED)
    if sh("docker", "image", "inspect", "clarus-moto:lab", check=False).returncode:
        shutil.rmtree(LAB / "moto", ignore_errors=True)
        sh("bash", "tools/ci/ops-moto.sh", LAB / "moto", "clarus-moto:lab", cwd=ROOT)
    context = LAB / "app"
    context.mkdir(exist_ok=True)
    shutil.copy(LAB / "aws/ca.pem", context)
    (context / "ca.pem").chmod(0o644)
    # The SDK identity chain, endpoint and CA are the only additions.
    (context / "Dockerfile").write_text(
        f"FROM {image}\nCOPY ca.pem /lab-ca.pem\nENV AWS_ACCESS_KEY_ID=synthetic AWS_SECRET_ACCESS_KEY=synthetic "
        f"AWS_EC2_METADATA_DISABLED=true AWS_CA_BUNDLE=/lab-ca.pem AWS_ENDPOINT_URL_SSM=https://{SSM}\n"
    )
    if extend_image:
        sh("docker", "build", "-t", "clarus-lab/app", context)
        image = "clarus-lab/app"
    digest = out("docker", "image", "inspect", "-f", "{{.Id}}", image)
    Path("/etc/clarus/stack.env").write_text(
        "CLARUS_ENV=staging\nAPP_REPOSITORY=clarus-lab/app\n"
        f"APP_SHA256={digest.removeprefix('sha256:')}\nAWS_DEFAULT_REGION=sa-east-1\nDB_HOST=db\n"
        "PUBLIC_HOST=clarus.test\nCLARUS_INSTITUTION_AI_RATE=100/hour\n"
        f"CLARUS_S3_ENDPOINT=https://{SSM}\nCLARUS_S3_REGION=sa-east-1\nCLARUS_S3_BUCKET=clarus-lab\n"
    )
    Path("/etc/clarus/stack.env").chmod(0o600)
    shutil.copy(LAB / "aws/ca.pem", "/etc/clarus/rds-ca.pem")
    Path("/etc/clarus/rds-ca.pem").chmod(0o644)
    shutil.copy(OPS / "caddy/lab-tls.conf", "/etc/clarus/caddy-tls")
    Path("/srv/clarus/.clarus-volume-v1").write_text(
        '{"version":1,"environment":"staging"}'
    )
    for ref in re.findall(
        r"image: \"?(docker\.io/\S+?@sha256:\w+)", (OPS / "compose.yaml").read_text()
    ):
        sh("docker", "pull", "-q", ref)
    sh("docker", "pull", "-q", PG)
    values = {name: secrets.token_urlsafe(40) for name in NAMES}
    owner = secrets.token_urlsafe(40)
    private = LAB / "secrets.json"
    private.write_text(json.dumps(values | {"owner": owner}))
    private.chmod(0o600)


def lab_secrets():
    return json.loads((LAB / "secrets.json").read_text())


def prepare_database():
    """Networks, simulated services and schema through the real entry points."""
    values = lab_secrets()
    owner = values.pop("owner")
    sh(
        "docker",
        "network",
        "create",
        "-o",
        "com.docker.network.bridge.name=br-clarus-aws",
        "clarus_aws",
        check=False,
    )
    start_ssm(values)
    start_database(owner, values["app"])
    for action in ("migrate", "grants", "verify_only"):
        assert maintenance(action).returncode == 0


# --- entry points -------------------------------------------------------------


def prepare(**overrides):
    return sh(OPS / "systemd/prepare", check=False, cwd=OPS, env=lab_env() | overrides)


def maintenance(action, payload=None, **overrides):
    if payload is None:
        payload = {"environment": "staging", "owner": lab_secrets()["owner"]}
    # fmt: off
    result = sh("python3", "-B", OPS / "secrets/maintenance.py", action, check=False,
                input=payload if isinstance(payload, str) else json.dumps(payload),
                env=lab_env() | overrides, cwd=OPS)
    # fmt: on
    assert not Path("/run/clarus-maintenance").exists(), (
        "maintenance runtime left behind"
    )
    assert lab_secrets()["owner"] not in result.stdout, "owner secret printed"
    return result


def clean_runtime():
    shutil.rmtree(RUN, ignore_errors=True)
    RUN.mkdir(mode=0o700)


def check_generation(result):
    values = lab_secrets()
    assert result.returncode == 0, result.stdout[-2000:]
    assert not [v for v in values.values() if v in result.stdout], "secret printed"
    live = RUN / "live"
    assert live.is_symlink() and len(list(RUN.iterdir())) == 2
    found = {str(p.relative_to(live.resolve())) for p in live.resolve().rglob("*")}
    server = ("ca.pem", "server.key", "server.pem", "users.acl", "valkey.conf")
    assert found == (
        {"api.env", "worker.env", "reconciler.env", "ca.pem", "broker", "cache"}
        | {f"{service}/{name}" for service in ("broker", "cache") for name in server}
    ), found
    assert live.resolve().stat().st_mode & 0o777 == 0o700
    assert live.resolve().stat().st_uid == 0
    for service in ("api", "worker", "reconciler"):
        path = live / f"{service}.env"
        assert path.stat().st_mode & 0o777 == 0o600 and path.stat().st_uid == 0
        env = dict(line.split("=", 1) for line in path.read_text().splitlines())
        assert env["DB_USER"] == "clarus_app" and env["DB_PASSWORD"] == values["app"]
        assert env["PGSSLMODE"] == "verify-full" and values["owner"] not in str(env)
        role = "worker" if service == "worker" else "producer"
        assert (
            env["CELERY_BROKER_URL"] == f"rediss://{role}:{values[role]}@broker:6379/0"
        )
        assert (
            env["CACHE_URL"] == f"rediss://throttle:{values['throttle']}@cache:6379/0"
        )
    for service in ("broker", "cache"):
        for path in (live / service).iterdir():
            assert path.stat().st_uid == 999 and path.stat().st_mode & 0o777 == 0o400
        sh(
            "openssl",
            "verify",
            "-CAfile",
            live / "ca.pem",
            live / service / "server.pem",
        )
    digest = lab_env()["APP_SHA256"]
    assert any((Path("/srv/clarus/static") / digest).iterdir())


def refused(result, reason):
    assert result.returncode, "unsafe input accepted: " + reason
    assert reason in result.stdout, f"not refused by {reason!r}: {result.stdout}"
    left = [p.name for p in RUN.iterdir()] if RUN.exists() else []
    assert not left, f"{reason}: left {left}"


def check_prepare():
    clean_runtime()
    refused(prepare(CLARUS_ENV="production"), "environment mismatch")
    refused(prepare(APP_SHA256="zz"), "invalid application digest")
    refused(prepare(APP_SHA256="1" * 64), "No such image")
    policy = OPS / "postgres/grants.sql"
    policy.rename(policy.with_suffix(".off"))
    try:
        refused(prepare(), "database policy")
    finally:
        policy.with_suffix(".off").rename(policy)
    # What Docker leaves when a container starts without a prepared runtime.
    (RUN / "live/broker").mkdir(parents=True)
    (RUN / "live/ca.pem").mkdir()
    check_generation(prepare())
    clean_runtime()
    (RUN / "live").mkdir()
    (RUN / "live/unknown").write_text("keep")
    assert prepare().returncode and (RUN / "live/unknown").read_text() == "keep"
    clean_runtime()


def check_distribute():
    values = lab_secrets()
    del values["owner"]
    stage = RUN / "stage"

    def distribute(content):
        clean_runtime()
        stage.mkdir(mode=0o700)
        (stage / "parameters.json").write_text(json.dumps(content))
        # fmt: off
        return sh("python3", "-B", OPS / "secrets/distribute.py", stage, check=False, env=lab_env(), cwd=OPS)
        # fmt: on

    result = distribute(values)
    assert result.returncode == 0 and not (stage / "parameters.json").exists()
    assert not list(stage.rglob("ca.key")) and not list(stage.rglob("*.csr"))
    acl = stage / "broker/users.acl"
    assert acl.is_file() and acl.stat().st_uid == 999, "no Valkey inputs"
    assert not [v for v in values.values() if v in result.stdout]
    assert distribute(values | {"app": "line\nbreak"}).returncode
    assert distribute({k: v for k, v in values.items() if k != "worker"}).returncode
    assert not (stage / "parameters.json").exists()
    clean_runtime()


def check_maintenance_input():
    owner = lab_secrets()["owner"]
    for payload, env in (
        ("not json", {}),
        ({"environment": "production", "owner": owner}, {}),
        ({"environment": "production", "owner": owner}, {"CLARUS_ENV": "production"}),
        ({"environment": "staging", "owner": " "}, {}),
        ({"environment": "staging", "owner": owner}, {"DB_HOST": ""}),
    ):
        assert maintenance("verify_only", payload, **env).returncode, (
            "unsafe owner input"
        )
    refuse = LAB / "refuse-volume"
    refuse.touch()
    try:
        assert maintenance("verify_only").returncode, "unvalidated volume accepted"
    finally:
        refuse.unlink()
    assert maintenance("unknown").returncode
    with holding_lock():
        result = maintenance("verify_only")
        assert result.returncode and "in progress" in result.stdout, "lock ignored"


def check_maintenance_jobs():
    assert maintenance("verify_only").returncode == 0
    sql("GRANT TRUNCATE ON django_migrations TO clarus_app", "clarus_local")
    assert maintenance("verify_only").returncode, "privilege drift accepted"
    assert maintenance("grants").returncode == 0
    assert maintenance("verify_only").returncode == 0
    names = out("docker", "ps", "-a", "--format", "{{.Names}}")
    assert "migrate" not in names and "grants" not in names


MUTATIONS = (
    ("systemd/prepare", 'python3 secrets/distribute.py "$stage"\n', "", "check_prepare"),
    ("systemd/prepare", 'chown 0:0 "$stage"\n', "", "check_prepare"),
    ("systemd/prepare", "trap 'rm -rf -- \"$stage\"' EXIT\nchown", "chown", "check_missing_parameter"),
    ("systemd/prepare", '["environment"] == os', '["environment"] or os', "check_prepare"),
    ("systemd/prepare", " -depth -type d -empty -delete", " -maxdepth 0", "check_prepare"),
    ("secrets/distribute.py", "    params.unlink()\n", "", "check_distribute"),
    ("secrets/distribute.py", "    prepare(root, values)\n", "", "check_distribute"),
    ("secrets/distribute.py", "any(ord(c) < 32 for c in str(v))", "False", "check_distribute"),
    ("secrets/maintenance.py", 'or payload.get("environment") != environment', "", "check_maintenance_input"),
    ("secrets/maintenance.py", '\n        != environment\n', "\n        == 0\n", "check_maintenance_input"),
    ("secrets/maintenance.py", 'subprocess.run(["/usr/local/sbin/clarus-mount-data"], check=True)', "pass", "check_maintenance_input"),
    ("secrets/maintenance.py", "fcntl.LOCK_EX | fcntl.LOCK_NB", "fcntl.LOCK_UN", "check_maintenance_input"),
    ("secrets/maintenance.py", '"-v", "verify_only=1", ', "", "check_maintenance_jobs"),
    ("secrets/maintenance.py", "        env.unlink(missing_ok=True)\n        runtime.rmdir()", "        pass", "check_maintenance_jobs"),
)  # fmt: skip


def check_missing_parameter():
    values = lab_secrets()
    del values["owner"]
    start_ssm({k: v for k, v in values.items() if k != "throttle"})
    try:
        clean_runtime()
        refused(prepare(), "incomplete SSM response")
    finally:
        start_ssm(values)


def check_imds_network(image):
    assert os.path.samefile("/proc/self/ns/net", NETWORK), "wrong laboratory network"
    fixture = runpy.run_path(str(ROOT / "tools/ci/iac-imds.py"))
    metadata, neighbour = fixture["METADATA"], fixture["NEIGHBOUR"]
    namespace = "clarus-imds-probe"
    interface = "clarus-imds"
    sh("ip", "netns", "add", namespace)
    server = None
    try:
        sh(
            "ip",
            "link",
            "add",
            interface,
            "type",
            "veth",
            "peer",
            "name",
            "eth0",
            "netns",
            namespace,
        )
        sh("ip", "addr", "add", "169.254.169.249/29", "dev", interface)
        sh("ip", "link", "set", interface, "up")
        for address in (metadata, neighbour):
            sh("ip", "route", "add", address + "/32", "dev", interface)
            sh("ip", "-n", namespace, "addr", "add", address + "/29", "dev", "eth0")
        sh("ip", "-n", namespace, "link", "set", "eth0", "up")
        sh("ip", "-n", namespace, "route", "add", "default", "via", "169.254.169.249")
        server = subprocess.Popen(
            ["ip", "netns", "exec", namespace, sys.executable, "-c", fixture["SERVER"]]
        )

        def reaches(network, address):
            result = sh(
                "docker",
                "run",
                "--rm",
                "--pull",
                "never",
                "--network",
                network,
                "--entrypoint",
                "python",
                image,
                "-c",
                fixture["CLIENT"],
                address,
                check=False,
                timeout=20,
            )
            assert result.returncode in {0, 3}, "metadata probe could not run"
            return result.returncode == 0

        until(
            lambda: reaches("clarus_aws", metadata),
            10,
            "synthetic metadata on AWS bridge",
        )
        assert reaches("clarus_aws", neighbour), "AWS bridge neighbour is blocked"
        assert reaches("bridge", neighbour), (
            "default bridge lacks a working control route"
        )
        assert not reaches("bridge", metadata), (
            "laboratory Docker bridge can reach IMDS"
        )
        say(
            "synthetic IMDS allowed only on the AWS bridge; neighbour reachable on both"
        )
    finally:
        try:
            if server is not None:
                server.terminate()
                server.wait(timeout=5)
        finally:
            sh("ip", "netns", "del", namespace)


def entries(image):
    # No simulated services yet: the network is created and SSM is unreachable.
    clean_runtime()
    refused(prepare(), "Could not connect to the endpoint")
    # fmt: off
    assert out("docker", "network", "inspect", "-f", '{{index .Options "com.docker.network.bridge.name"}}', "clarus_aws") == "br-clarus-aws"
    # fmt: on
    say("prepare refused an unreachable SSM and created the approved bridge")
    check_imds_network(image)
    values = lab_secrets()
    owner = values.pop("owner")
    start_ssm(values)
    start_database(owner, values["app"])
    assert maintenance("grants").returncode, "grants accepted before migrations"
    for action in ("migrate", "grants"):
        result = maintenance(action)
        assert result.returncode == 0, result.stdout[-2000:]
    checks = (
        "prepare",
        "missing_parameter",
        "distribute",
        "maintenance_input",
        "maintenance_jobs",
    )
    for name in checks:
        globals()["check_" + name]()
        say(f"{name}: shipped entry point passed")
    for number, (name, old, new, check) in enumerate(MUTATIONS, 1):
        path = OPS / name
        source = path.read_text()
        assert source.count(old) == 1, (name, old)
        path.write_text(source.replace(old, new))
        try:
            globals()[check]()
        except AssertionError:
            say(f"regression {number}/{len(MUTATIONS)} detected by {check} in {name}")
        else:
            raise SystemExit(f"regression {number} was not detected: {name}: {old!r}")
        finally:
            path.write_text(source)
            shutil.rmtree("/run/clarus-maintenance", ignore_errors=True)
            clean_runtime()


# --- unit scenarios -----------------------------------------------------------


def show(name, unit=UNIT):
    return out("systemctl", "show", "-p", name, "--value", unit)


def journal():
    return out("journalctl", "-u", UNIT, "-o", "cat", "--no-pager", "-n", "60")


def start(check=True):
    sh("systemctl", "reset-failed", UNIT, check=False)
    result = sh("systemctl", "start", UNIT, check=False)
    if check and result.returncode:
        raise AssertionError(f"{UNIT} did not start:\n{result.stdout}\n{evidence()}")
    return result


def ids():
    # fmt: off
    rows = out("docker", "ps", "--no-trunc", "--filter", "label=com.docker.compose.project=clarus",
               "--format", '{{.Label "com.docker.compose.service"}} {{.ID}}')
    # fmt: on
    return dict(row.split() for row in rows.splitlines())


def port_open(port=443):
    # Docker publishes through its proxy or through NAT. Try a connection.
    return not sh(
        "timeout", "2", "bash", "-c", f"</dev/tcp/127.0.0.1/{port}", check=False
    ).returncode


def closed():
    return not ids() and not port_open(443) and not port_open(80)


def kill(service):
    """Kill the container's init. ``docker kill`` would count as a manual stop."""
    os.kill(
        int(out("docker", "inspect", "-f", "{{.State.Pid}}", ids()[service])),
        signal.SIGKILL,
    )


def configure(**settings):
    # Systemd keeps the shipped order, conditions and commands.
    unit = {k: settings.pop(k) for k in list(settings) if k.startswith("StartLimit")}
    text = "[Unit]\n" + "".join(f"{k}={v}\n" for k, v in unit.items())
    text += "[Service]\n" + "".join(f"{k}={v}\n" for k, v in settings.items())
    DROPIN.parent.mkdir(exist_ok=True)
    DROPIN.write_text(text)
    sh("systemctl", "daemon-reload")


FAST = {"RestartSec": 3, "StartLimitBurst": 100}


def healthy(previous=None, count=None):
    if show("ActiveState") != "active":
        return False
    current = ids()
    if set(current) != set(SERVICES):
        return False
    return not previous or not set(current.values()) & set(previous.values())


def assert_coordinated(since):
    """Docker started nothing by itself, and the ingress was the last to start."""
    # fmt: off
    events = out("docker", "events", "--since", str(since), "--until", str(time.time()),
                 "--filter", "type=container", "--filter", "event=start",
                 "--filter", "label=com.docker.compose.project=clarus",
                 "--format", '{{index .Actor.Attributes "com.docker.compose.service"}}').splitlines()
    # fmt: on
    assert set(events[:2]) == {"broker", "cache"}, events
    assert events[2:] == ["api", "worker", "reconciler", "api", "ingress"], events
    for container in ids().values():
        policy = out(
            "docker",
            "inspect",
            "-f",
            "{{.HostConfig.RestartPolicy.Name}} {{.RestartCount}}",
            container,
        )
        assert policy == "no 0", policy


def recover(what, action, limit=240):
    previous, since = ids(), time.time()
    action()
    took = until(lambda: healthy(previous), limit, what)
    assert port_open()
    assert_coordinated(since)
    say(f"{what}: coordinated recovery in {took:.0f} s, order verified")


@contextmanager
def holding_lock():
    # fmt: off
    holder = subprocess.Popen(["flock", "/run/clarus-operation.lock", "sh", "-c", "echo held; exec sleep 600"],
                              stdout=subprocess.PIPE, text=True)
    # fmt: on
    try:
        assert holder.stdout.readline() == "held\n"
        yield
    finally:
        holder.kill()
        # The descriptor is inherited by the child of flock.
        sh("pkill", "-f", "^sleep 600$", check=False)
        holder.wait()


def shipped_policy():
    """Recovery with the delivered limits, without any lab setting."""
    # fmt: off
    limits = {"Restart": "on-failure", "RestartUSec": "30s", "StartLimitBurst": "6", "StartLimitIntervalUSec": "2h",
              "TimeoutStopUSec": "8min 40s", "TimeoutStartUSec": "10min", "Type": "notify", "RestartPreventExitStatus": "78"}
    # fmt: on
    for name, value in limits.items():
        assert show(name) == value, (name, show(name))
    start()
    assert healthy()
    recover("API process killed, shipped limits", lambda: kill("api"))


def reconciler_and_ingress():
    recover("reconciler killed", lambda: kill("reconciler"))
    recover("ingress killed", lambda: kill("ingress"))


def unhealthy_service():
    """A hung service is reported. Only a lost container starts a recovery."""
    previous = ids()
    rows = out("docker", "top", previous["api"], "-eo", "pid").splitlines()[1:]
    for pid in rows:
        os.kill(int(pid), signal.SIGSTOP)
    try:
        until(lambda: "degraded, unhealthy: api" in journal(), 180, "diagnosis")
        assert "unhealthy: api" in show("StatusText")
        time.sleep(12)
        assert ids() == previous and show("ActiveState") == "active"
    finally:
        for pid in rows:
            os.kill(int(pid), signal.SIGCONT)
    until(lambda: show("StatusText") == "running", 60, "return to health")
    say("unhealthy API: reported in the unit status, not restarted")


def data_services():
    recover("broker killed", lambda: kill("broker"))
    recover("cache killed", lambda: kill("cache"))


def worker():
    previous = ids()
    # The supervisor inside the container keeps handling its own child.
    # fmt: off
    sh("docker", "exec", previous["worker"], "python", "-c",
       "import os,signal,glob\n"
       "for p in glob.glob('/proc/[0-9]*/stat'):\n"
       "    f=open(p).read().rsplit(')',1)[1].split(); n=int(p.split('/')[2])\n"
       "    c=open(f'/proc/{n}/cmdline').read()\n"
       "    if 'celery' in c and 'worker_supervisor' not in c: os.kill(n, signal.SIGKILL)")
    # fmt: on
    until(
        lambda: "worker.restart_scheduled" in out("docker", "logs", previous["worker"]),
        20,
        "worker supervisor",
    )
    time.sleep(15)
    assert ids() == previous and healthy()
    say("Celery killed: the worker supervisor recovered it in the same container")
    recover("worker container killed", lambda: kill("worker"))


def intentional_stop():
    before = show("NRestarts")
    sh("systemctl", "stop", UNIT)
    assert (
        closed() and show("ActiveState") == "inactive" and show("Result") == "success"
    )
    time.sleep(12)
    assert (
        closed()
        and show("ActiveState") == "inactive"
        and show("NRestarts") in {before, "0"}
    )
    say("intentional stop: complete and not restarted")
    start()


def pending_deployment():
    PLAN.parent.mkdir(exist_ok=True)
    PLAN.write_text('{"phase":"deploying"}')
    kill("api")
    until(lambda: show("ActiveState") == "failed", 120, "refusal while deploying")
    assert show("ExecMainStatus") == "78"
    for _ in range(10):
        assert closed(), "ingress or service running during a pending deployment"
        time.sleep(1)
    assert show("ActiveState") == "failed"
    assert start(check=False).returncode and closed()
    PLAN.write_text('{"phase":"completed"}')
    start()
    assert healthy() and port_open()
    PLAN.unlink()
    say("pending deployment: everything closed, no retries; started after completion")


def partial_start():
    sh("systemctl", "stop", UNIT)
    sh("systemctl", "start", "--no-block", UNIT)
    until(lambda: "worker" in ids(), 90, "partial start")
    assert "ingress" not in ids()
    since = time.time()
    os.kill(int(show("MainPID")), signal.SIGKILL)
    until(lambda: not ids(), 60, "cleanup of a partial start")
    until(healthy, 200, "recovery of a partial start")
    assert_coordinated(since)
    say("start interrupted after the worker: cleaned and recovered")


def negative_readiness():
    """A dependency outage closes the stack, is retried and has a limit."""
    configure(RestartSec=3, StartLimitBurst=3)
    sh("docker", "stop", "lab-db")
    kill("api")
    until(lambda: show("ActiveState") == "failed", 240, "exhaustion")
    assert closed() and show("ActiveState") == "failed"
    text = journal()
    for expected in ("start failed", "stop complete", "repeated too quickly"):
        assert expected in text, expected
    sh("docker", "start", "lab-db")
    wait_database()
    time.sleep(12)
    assert closed(), "an exhausted unit came back without the operator"
    assert sh("systemctl", "start", UNIT, check=False).returncode, "limit not enforced"
    configure(**FAST)
    start()
    assert healthy()
    say(
        "persistent outage: attempts exhausted and closed; operator start works afterwards"
    )
    sh("docker", "stop", "lab-db")
    kill("reconciler")
    until(lambda: "start failed" in journal() and not ids(), 120, "transient outage")
    sh("docker", "start", "lab-db")
    until(healthy, 200, "automatic return after a transient outage")
    say("transient outage: recovered by a later attempt")


def administrative_operation():
    previous = ids()
    # fmt: off
    sh("docker", "run", "-d", "--name", "lab-job", "--network", "clarus_maintenance",
       "--label", "com.docker.compose.project=clarus", "--label", "com.docker.compose.service=migrate",
       "--label", "com.docker.compose.oneoff=True", "--entrypoint", "sleep", PG, "900")
    # fmt: on
    with holding_lock():
        kill("reconciler")
        time.sleep(25)
        current = {k: v for k, v in ids().items() if k != "migrate"}
        assert current == {k: v for k, v in previous.items() if k != "reconciler"}
        assert "recovery deferred" in journal()
    until(lambda: healthy_with_job(previous), 240, "deferred recovery")
    assert out("docker", "inspect", "-f", "{{.State.Running}}", "lab-job") == "true"
    sh("docker", "rm", "-f", "lab-job")
    say(
        "administrative operation: recovery deferred, its job untouched, recovered afterwards"
    )
    sh("systemctl", "stop", UNIT)
    sh("systemctl", "start", "--no-block", UNIT)
    until(lambda: "broker" in ids(), 90, "start in progress")
    assert "in progress" in maintenance("verify_only").stdout
    until(healthy, 200, "start")
    assert maintenance("verify_only").returncode == 0
    say("maintenance refused during a coordinated start and accepted afterwards")


def healthy_with_job(previous):
    current = ids()
    current.pop("migrate", None)
    return (
        show("ActiveState") == "active"
        and set(current) == set(SERVICES)
        and not set(current.values()) & set(previous.values())
    )


def planned_daemon_restart():
    recover(
        "planned daemon restart",
        lambda: sh("systemctl", "restart", "docker.service"),
        300,
    )


def daemon_crash():
    began = time.time()

    def crash():
        os.kill(int(show("MainPID", "docker.service")), signal.SIGKILL)

    recover("daemon SIGKILL", crash, 300)
    text = out(
        "journalctl",
        "-u",
        UNIT,
        "-o",
        "short-unix",
        "--no-pager",
        "--since",
        f"@{began:.0f}",
    )
    unknown = [
        float(line.split()[0]) for line in text.splitlines() if "UNKNOWN" in line
    ]
    assert unknown, "a stop without the daemon was not reported as unknown"
    say(
        f"daemon SIGKILL: stop ended as UNKNOWN {unknown[0] - began:.1f} s after the crash (unit limit 520 s)"
    )


def daemon_relaunch_failure():
    """The first relaunch of Docker fails too, because the volume is refused."""
    refuse = LAB / "refuse-volume"

    def crash():
        refuse.touch()
        os.kill(int(show("MainPID", "docker.service")), signal.SIGKILL)
        until(lambda: "UNKNOWN" in journal(), 60, "stop without the daemon")
        time.sleep(5)
        assert show("ActiveState", "docker.service") != "active"
        refuse.unlink()

    try:
        recover("daemon crash with a failed relaunch", crash, 300)
    finally:
        refuse.unlink(missing_ok=True)


def host_loss():
    """Same sequence as the independent review: everything dies, /run is empty."""
    PLAN.parent.mkdir(exist_ok=True)
    PLAN.write_text('{"phase":"deploying"}')
    pids = [out("docker", "inspect", "-f", "{{.State.Pid}}", i) for i in ids().values()]
    pids += [show("MainPID", "docker.service"), show("MainPID")]
    shims = sh("pgrep", "-f", "containerd-shim", check=False).stdout.split()
    since = time.time()
    for pid in [*pids[-2:], *shims, *pids[:-2]]:
        try:
            os.kill(int(pid), signal.SIGKILL)
        except ProcessLookupError:
            pass
    until(
        lambda: sh("docker", "ps", check=False, timeout=60).returncode == 0,
        60,
        "daemon return",
    )
    until(lambda: show("ActiveState") == "failed", 120, "refusal after the host loss")
    for _ in range(20):
        assert closed(), "Docker restarted the stack by itself"
        assert not RUN.exists() or not (RUN / "live").exists(), (
            "Docker recreated runtime paths"
        )
        time.sleep(1)
    started = out("docker", "events", "--since", str(since), "--until", str(time.time()), "--filter", "event=start",
                  "--filter", "label=com.docker.compose.project=clarus", "--format", "{{.Actor.ID}}")  # fmt: skip
    assert not started, started
    PLAN.write_text('{"phase":"completed"}')
    wait_database()
    start()
    assert healthy()
    PLAN.unlink()
    say(
        "host loss while deploying: nothing restarted; first start after completion succeeded"
    )


def slow_service(seconds):
    """A runtime container that ignores SIGTERM, to keep a stop in progress."""
    # fmt: off
    sh("docker", "run", "-d", "--name", "lab-slow", "--network", "none", "--stop-signal", "TERM", "--stop-timeout", seconds,
       "--label", "com.docker.compose.project=clarus", "--label", "com.docker.compose.service=api",
       "--label", "com.docker.compose.oneoff=True", "--entrypoint", "sh", PG, "-c", "trap '' TERM; while :; do sleep 1; done")
    # fmt: on


def measured_stop():
    began = time.monotonic()
    sh("systemctl", "stop", UNIT)
    return time.monotonic() - began


def unresponsive_daemon():
    daemon = int(show("MainPID", "docker.service"))
    os.kill(daemon, signal.SIGSTOP)
    try:
        took = measured_stop()
        assert "result UNKNOWN" in journal() and show("ActiveState") == "failed"
        assert took < 60, took
    finally:
        os.kill(daemon, signal.SIGCONT)
    say(
        f"frozen daemon: stop ended as UNKNOWN in {took:.1f} s; not declared as stopped"
    )
    assert ids(), "the scenario expected containers to survive"
    start()
    assert healthy()
    say("start after an unknown stop: leftovers were stopped first")


def daemon_lost_during_stop():
    slow_service(120)
    stopping = subprocess.Popen(["systemctl", "stop", UNIT])
    time.sleep(5)
    assert stopping.poll() is None
    daemon = int(show("MainPID", "docker.service"))
    os.kill(daemon, signal.SIGSTOP)
    began = time.monotonic()
    try:
        stopping.wait(120)
    finally:
        os.kill(daemon, signal.SIGCONT)
    assert "result UNKNOWN" in journal()
    say(
        f"daemon lost during a graceful stop: detected in {time.monotonic() - began:.1f} s, reported UNKNOWN"
    )
    sh("docker", "rm", "-f", "lab-slow")
    start()


def stop_budget():
    program = OPS / "systemd/stack"
    source = program.read_text()
    assert source.count("STOP_BUDGET = 480") == 1
    program.write_text(source.replace("STOP_BUDGET = 480", "STOP_BUDGET = 12"))
    slow_service(60)
    try:
        took = measured_stop()
        assert "stop INCOMPLETE after the 12 s budget" in journal()
        assert show("ActiveState") == "failed" and 12 <= took < 30, took
    finally:
        program.write_text(source)
        sh("docker", "rm", "-f", "lab-slow")
    say(f"budget reduced from 480 to 12 s: stop ended as INCOMPLETE in {took:.1f} s")
    start()
    slow_service(20)
    took = measured_stop()
    assert "stop complete" in journal() and closed() and took >= 20
    say(
        f"grace period of 20 s respected inside the shipped budget: complete in {took:.1f} s"
    )


# fmt: off
GROUPS = {
    "services": (shipped_policy, reconciler_and_ingress, unhealthy_service, intentional_stop, pending_deployment),
    "dependencies": (data_services, worker, partial_start, negative_readiness),
    "daemon": (planned_daemon_restart, daemon_crash, daemon_relaunch_failure, host_loss),
    "shutdown": (administrative_operation, unresponsive_daemon, daemon_lost_during_stop, stop_budget),
}
# fmt: on


def scenarios(group):
    prepare_database()
    try:
        for scenario in GROUPS[group]:
            if scenario is not shipped_policy and not DROPIN.exists():
                configure(**FAST)
                if show("ActiveState") != "active":
                    start()
            scenario()
        for value in lab_secrets().values():
            assert value not in out("journalctl", "-o", "cat", "--no-pager"), (
                "secret in the journal"
            )
        say("no synthetic secret in the system journal")
    except BaseException:
        print(evidence(), file=sys.stderr)
        raise


def main():
    disposable = (
        os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
        or Path("/.dockerenv").exists()
    )
    if not disposable or os.getuid() or sh("docker", "ps", "-q").stdout.strip():
        raise SystemExit("requires root on an idle disposable host")
    isolate()
    image, group = sys.argv[1:]
    os.umask(0o022)
    setup(image)
    say("host prepared")
    entries(image) if group == "entries" else scenarios(group)


if __name__ == "__main__":
    main()
