"""Replay the rendered service networks against a private metadata listener."""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("iac_imds", ROOT / "tools/ci/iac-imds.py")
lab = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lab)
run = lab.run


def inside(model):
    os.environ["PATH"] += ":/usr/sbin:/sbin"
    run("mount", "-t", "tmpfs", "tmpfs", "/run")
    Path("/proc/sys/net/ipv4/ip_forward").write_text("1")
    bridges = {}
    for i, (net, props) in enumerate(model["networks"].items(), 1):
        dev = "br-clarus-aws" if net == "aws" else "br-" + net
        run("ip", "link", "add", dev, "type", "bridge")
        run("ip", "addr", "add", f"192.0.{i}.1/24", "dev", dev)
        run("ip", "link", "set", dev, "up")
        bridges[net] = (dev, i)
    for n, (name, svc) in enumerate(model["services"].items(), 2):
        run("ip", "netns", "add", name)
        for net in svc["networks"]:
            bridge, i = bridges[net]
            v = f"v{n}-{i}"
            run(
                "ip",
                "link",
                "add",
                v,
                "type",
                "veth",
                "peer",
                "name",
                net,
                "netns",
                name,
            )
            run("ip", "link", "set", v, "master", bridge)
            run("ip", "link", "set", v, "up")
            run("ip", "-n", name, "addr", "add", f"192.0.{i}.{n}/24", "dev", net)
            run("ip", "-n", name, "link", "set", net, "up")
            if not model["networks"][net].get("internal"):
                run("ip", "-n", name, "route", "add", "default", "via", f"192.0.{i}.1")
    run("ip", "netns", "add", "metadata")
    run(
        "ip",
        "link",
        "add",
        "v-meta",
        "type",
        "veth",
        "peer",
        "name",
        "eth0",
        "netns",
        "metadata",
    )
    run("ip", "addr", "add", "169.254.169.1/24", "dev", "v-meta")
    run("ip", "link", "set", "v-meta", "up")
    for address in (lab.METADATA, lab.NEIGHBOUR):
        run("ip", "-n", "metadata", "addr", "add", address + "/24", "dev", "eth0")
    run("ip", "-n", "metadata", "link", "set", "eth0", "up")
    run("ip", "-n", "metadata", "route", "add", "default", "via", "169.254.169.1")
    server = subprocess.Popen(
        ["ip", "netns", "exec", "metadata", sys.executable, "-c", lab.SERVER]
    )
    try:
        for _ in range(25):
            if lab.reaches("api", lab.METADATA):
                break
            time.sleep(0.1)
        run("sh", str(ROOT / "infra/modules/host/imds-filter.sh"))
        run("iptables", "-I", "FORWARD", "1", "-j", "DOCKER-USER")
        for name in model["services"]:
            assert lab.reaches(name, lab.NEIGHBOUR) == (name not in {"cache", "broker"})
            allowed = name in {"api", "worker", "reconciler"}
            assert lab.reaches(name, lab.METADATA) == allowed, name
            print(name, "allowed" if allowed else "denied")
    finally:
        server.terminate()
        server.wait()


if __name__ == "__main__":
    if len(sys.argv) == 4:
        assert all(
            os.readlink("/proc/self/ns/" + ns) != old
            for ns, old in zip(("net", "mnt"), sys.argv[2:], strict=True)
        )
        inside(json.loads(Path(sys.argv[1]).read_text()))
    else:
        env = os.environ | {
            "APP_REPOSITORY": "lab.invalid/clarus",
            "APP_SHA256": "1" * 64,
            "CLARUS_ENV": "staging",
            "PUBLIC_HOST": "clarus.test",
            "AWS_DEFAULT_REGION": "sa-east-1",
        }
        with tempfile.NamedTemporaryFile() as out:
            subprocess.run(
                [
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
                ],
                env=env,
                stdout=out,
                check=True,
            )
            if (
                run(
                    "unshare",
                    "-rnm",
                    "ip",
                    "link",
                    "add",
                    "probe",
                    "type",
                    "bridge",
                    check=False,
                ).returncode
                == 0
            ):
                launcher = ["unshare", "-rnm"]
            else:
                launcher = ["sudo", "-n", "unshare", "-nm"]
            subprocess.run(
                [
                    *launcher,
                    sys.executable,
                    __file__,
                    out.name,
                    os.readlink("/proc/self/ns/net"),
                    os.readlink("/proc/self/ns/mnt"),
                ],
                check=True,
            )
