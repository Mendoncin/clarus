"""Exercise the production Compose model with disposable paths and local logging."""

import json
import os
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ops/secrets"))
from distribute import distribute  # noqa: E402
from maintenance import run_maintenance  # noqa: E402
from read import NAMES, fetch  # noqa: E402


def run(*cmd, **kwargs):
    return subprocess.run(cmd, check=True, text=True, **kwargs)


def prepare_inputs(stage, image):
    from secrets import token_urlsafe
    from unittest.mock import Mock

    names = [f"/clarus/staging/runtime/{k}" for k in NAMES]
    client = Mock()
    rows = [
        {"Name": k, "Value": token_urlsafe(40), "Type": "SecureString"} for k in names
    ]
    client.get_parameters.return_value = {"Parameters": rows[:-1]}
    try:
        fetch(client, "staging")
    except ValueError:
        pass
    else:
        raise AssertionError("missing parameter accepted")
    client.get_parameters.return_value = {"Parameters": rows}
    params = fetch(client, "staging")
    client.get_parameters.assert_called_with(Names=names, WithDecryption=True)
    params["app"] = (stage.parent / "app.password").read_text().strip()
    stage.mkdir(mode=0o700)
    parameter_file = stage / "parameters.json"
    parameter_file.write_text(json.dumps(params))
    distribute(stage, os.environ, params)
    # Only TLS material needs to be chowned to container UID 999. The host
    # runner retains access to its own env files, including with rootful Docker.
    try:
        run(
            "docker",
            "run",
            "--rm",
            "--network",
            "none",
            "--user",
            "0:0",
            "-v",
            f"{stage}:/stage",
            "-v",
            f"{ROOT}/ops:/ops:ro",
            image,
            "python",
            "-B",
            "-c",
            "import json,sys; from pathlib import Path; sys.path.insert(0,'/ops/valkey'); from prepare import prepare; prepare(Path('/stage'),json.loads(Path('/stage/parameters.json').read_bytes()))",
        )
    finally:
        parameter_file.unlink()
    assert not (stage / "ca.key").exists()
    # Synthetic credentials are available through the normal SDK identity chain.
    # The fixture has no access to IMDS or to the internet.
    for service in ("api", "worker", "reconciler"):
        with (stage / f"{service}.env").open("a") as stream:
            stream.write("AWS_ACCESS_KEY_ID=" + token_urlsafe(24) + "\n")
            stream.write("AWS_SECRET_ACCESS_KEY=" + token_urlsafe(32) + "\n")
            stream.write("CLARUS_S3_CA_FILE=/run/clarus/s3-ca.pem\n")


def check_logs(cmd, stage):
    from urllib.parse import unquote, urlsplit

    values = set()
    for service in ("api", "worker", "reconciler"):
        env = dict(
            line.split("=", 1)
            for line in (stage / f"{service}.env").read_text().splitlines()
        )
        for name in (
            "DB_PASSWORD",
            "DJANGO_SECRET_KEY",
            "OPENAI_API_KEY",
            "AWS_ACCESS_KEY_ID",
            "AWS_SECRET_ACCESS_KEY",
        ):
            values.add(env[name])
        for name in ("CELERY_BROKER_URL", "CACHE_URL"):
            values.add(unquote(urlsplit(env[name]).password))
        assert env["DB_USER"] == "clarus_app" and "CLARUS_PROCESS_ROLE" not in env
    assert not any(
        (stage / f"{service}.env").exists() for service in ("migrate", "grants")
    )
    logs = run(*cmd, "logs", "--no-color", capture_output=True)
    assert all(secret not in logs.stdout + logs.stderr for secret in values), (
        "runtime secret exposed in service logs"
    )
    print(
        "No synthetic runtime password or key found in service logs; owner absent from runtime files"
    )


class ComposeLoader(yaml.SafeLoader):
    def construct_document(self, node):
        # Check the source graph before YAML merges insert inherited keys.
        pending, visited = [node], set()
        while pending:
            item = pending.pop()
            if item in visited:
                continue
            visited.add(item)
            if isinstance(item, yaml.MappingNode):
                keys = set()
                for key, value in item.value:
                    if not isinstance(key, yaml.ScalarNode) or key.value in keys:
                        raise ValueError("invalid or duplicate key in Compose mapping")
                    keys.add(key.value)
                    pending.append(value)
            if isinstance(item, yaml.SequenceNode):
                pending.extend(item.value)
        return super().construct_document(node)


def compose_source(text):
    model = yaml.load(text, Loader=ComposeLoader)
    if not isinstance(model, dict) or "include" in model:
        raise ValueError("expected a single self-contained Compose document")
    if not isinstance(model.get("services"), dict):
        raise ValueError("expected a Compose services mapping")
    return model["services"]


def env_file(services, service, source, target):
    # Compose 2.38 omits env_file from the model rendered with --no-env-resolution.
    # Tie the replacement to the production declaration instead of masking its drift.
    definition = services.get(service)
    expected = {"path": source, "format": "raw", "required": False}
    if (
        not isinstance(definition, dict)
        or "extends" in definition
        or definition.get("env_file") != [expected]
        or definition["env_file"][0]["required"] is not False
    ):
        raise ValueError(f"{service}: unexpected env_file")
    return [{**expected, "path": str(target)}]


def main(tmp, net, image):
    os.umask(0o077)
    os.environ.update(
        APP_REPOSITORY="lab.invalid/clarus",
        APP_SHA256="1" * 64,
        PUBLIC_HOST="clarus.test",
        CLARUS_ENV="staging",
        AWS_DEFAULT_REGION="sa-east-1",
        CLARUS_S3_REGION="sa-east-1",
        CLARUS_S3_ENDPOINT="https://objects.clarus.internal",
        CLARUS_S3_BUCKET="clarus-lab",
        CLARUS_INSTITUTION_AI_RATE="100/hour",
        DB_HOST="db",
    )
    declared = compose_source((ROOT / "ops/compose.yaml").read_text())
    stage = tmp / "runtime"
    prepare_inputs(stage, image)
    model = json.loads(
        run(
            "docker",
            "compose",
            "-f",
            str(ROOT / "ops/compose.yaml"),
            "--profile",
            "maintenance",
            "config",
            "--no-env-resolution",
            "--format",
            "json",
            capture_output=True,
        ).stdout
    )
    model["name"] = net
    services = model["services"]
    # Only the coordinated unit may start a container again.
    assert {v.get("restart", "no") for v in services.values()} == {"no"}
    assert {k for k, v in services.items() if v.get("ports")} == {"ingress"}
    assert {x["target"] for x in services["ingress"]["ports"]} == {80, 443}
    for svc in services.values():
        assert (
            sum(not model["networks"][k].get("internal") for k in svc["networks"]) <= 1
        )
        assert "@sha256:" in svc["image"] and "build" not in svc
        assert not svc.get("privileged") and svc.get("network_mode") != "host"
        assert all(
            "docker.sock" not in mount.get("source", "")
            and not mount["target"].startswith("/app")
            for mount in svc.get("volumes", [])
        )
    for k, n in model["networks"].items():
        n["name"] = net if k == "aws" else f"{net}-{k}"
        if k != "aws":
            subnet = {"data": 1, "edge": 2, "public": 3, "maintenance": 4}[k]
            n["ipam"] = {"config": [{"subnet": f"198.19.240.{subnet * 32}/27"}]}
    maintenance_net = f"{net}-maintenance"
    model["networks"]["maintenance"] = {"name": maintenance_net, "external": True}
    del services["ingress"]["ports"]
    services["ingress"]["networks"]["edge"] = {"aliases": ["clarus.test"]}
    for k, svc in services.items():
        svc["logging"] = {"driver": "local"}
        if k in {"api", "worker", "reconciler"}:
            svc["image"] = image
            svc["env_file"] = env_file(
                declared, k, f"/run/clarus/live/{k}.env", stage / f"{k}.env"
            )
            svc["environment"] = {"AWS_EC2_METADATA_DISABLED": "true"}
            svc["volumes"].append(
                {
                    "type": "bind",
                    "source": str(tmp / "s3.pem"),
                    "target": "/run/clarus/s3-ca.pem",
                    "read_only": True,
                }
            )
        if k in {"migrate", "grants"}:
            svc["env_file"] = env_file(
                declared,
                k,
                f"/run/clarus-maintenance/{k}.env",
                tmp / "maintenance" / f"{k}.env",
            )
            if k == "migrate":
                svc["image"] = image
        for m in svc["volumes"]:
            source = m["source"]
            if source.startswith("/srv/clarus/static/"):
                source = str(tmp / "static")
            elif source.startswith("/srv/clarus/"):
                source = str(tmp / source.split("/")[-1])
            else:
                source = (
                    source.replace("/run/clarus/live", str(stage))
                    .replace("/etc/clarus/rds-ca.pem", str(tmp / "ca.pem"))
                    .replace(
                        "/etc/clarus/caddy-tls", str(ROOT / "ops/caddy/lab-tls.conf")
                    )
                )
            if m["target"] in {"/policy/grants.sql", "/policy/defaults.sql"}:
                source = str(ROOT / "deploy/postgres" / Path(m["target"]).name)
            m["source"] = source
    run(
        "docker",
        "run",
        "--rm",
        "--network",
        "none",
        "--user",
        "0:0",
        "-v",
        f"{tmp}:/lab",
        image,
        "sh",
        "-ec",
        "mkdir /lab/static /lab/broker /lab/cache /lab/caddy; cp -a /app/staticfiles/. /lab/static/; chown 999:999 /lab/broker /lab/cache",
    )
    path = tmp / "compose.json"
    path.write_text(json.dumps(model))
    cmd = ["docker", "compose", "-f", str(path)]
    stack = tmp / "stack"
    phase = tmp / "check-phase"
    phase.write_text(
        (ROOT / "ops/systemd/check-phase")
        .read_text()
        .replace("/srv/clarus/deploy/plan.json", str(tmp / "absent-plan.json"))
    )
    phase.chmod(0o700)
    stack.write_text(
        (ROOT / "ops/systemd/stack")
        .read_text()
        .replace("/opt/clarus-ops/compose.yaml", str(path))
        .replace("/run/clarus/live", str(stage))
        .replace("/run/clarus-operation.lock", str(tmp / "operation.lock"))
        .replace("/srv/clarus/deploy/plan.json", str(tmp / "absent-plan.json"))
        .replace('PROJECT = "clarus"', f'PROJECT = "{net}"')
    )
    run(
        "docker",
        "network",
        "create",
        "--internal",
        "--subnet",
        "198.19.240.128/27",
        maintenance_net,
    )
    try:
        run(
            "docker",
            "network",
            "connect",
            "--alias",
            "db",
            maintenance_net,
            f"{net}-db",
        )
        for action in ("migrate", "grants", "verify_only"):
            run_maintenance(
                action,
                (tmp / "owner.password").read_text().strip(),
                "db",
                tmp / "maintenance",
                compose_file=path,
            )
        assert not (tmp / "maintenance").exists()
        print(
            "Actual Compose maintenance jobs passed and owner files removed", flush=True
        )
        run("python3", str(stack), "start")

        def api(*args, **kw):
            return run(*cmd, "exec", "-T", "api", *args, **kw)

        seed = """from apps.institutions.models import Institution
from apps.assistants.models import Assistant
i=Institution.objects.create(name='Lab',slug='lab')
Assistant.objects.create(name='Lab',institution=i,widget_enabled=True,public_id='11111111-1111-4111-8111-111111111111')"""
        api("python", "manage.py", "shell", "-c", seed)
        cid = run(*cmd, "ps", "-q", "ingress", capture_output=True).stdout.strip()
        run(
            "docker",
            "cp",
            cid + ":/data/caddy/pki/authorities/local/root.crt",
            str(tmp / "ingress.crt"),
        )
        api(
            "python",
            "-c",
            "import sys;open('/tmp/ingress.crt','w').write(sys.stdin.read())",
            input=(tmp / "ingress.crt").read_text(),
        )
        api("python", "-", input=(ROOT / "tools/ci/ops-http.py").read_text())
        api("python", "-", input=(ROOT / "tools/ci/ops-s3.py").read_text())
        valkey = (ROOT / "tools/ci/ops-valkey.py").read_text()
        api("python", "-", input=valkey)
        run(*cmd, "exec", "-T", "worker", "python", "-", input=valkey)
        run(*cmd, "restart", "broker", "cache")
        run(*cmd, "up", "-d", "--wait", "broker", "cache")
        api("python", "-", "persisted", input=valkey)
        check_logs(cmd, stage)
        run("python3", str(stack), "stop")
        left = run(*cmd, "ps", "-a", "-q", capture_output=True).stdout
        assert not left.strip(), "stop left runtime containers"
    finally:
        try:
            run(*cmd, "down", "-v")
        finally:
            run("docker", "network", "disconnect", maintenance_net, f"{net}-db")
            run("docker", "network", "rm", maintenance_net)


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2], sys.argv[3])
