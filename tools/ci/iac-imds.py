"""Exercise the real metadata filter with packets in throwaway network namespaces.

No Docker, EC2 or host network is involved. The namespaces disappear on exit.
"""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
METADATA = "169.254.169.254"
NEIGHBOUR = "169.254.169.253"
SERVER = (
    "import socket,threading\n"
    "def serve(a):\n"
    "    s=socket.create_server((a,80))\n"
    "    while True: s.accept()[0].close()\n"
    f"for a in ('{METADATA}','{NEIGHBOUR}'):\n"
    "    threading.Thread(target=serve,args=(a,)).start()\n"
)
CLIENT = (
    "import socket,sys\n"
    "try: socket.create_connection((sys.argv[1],80),1).close()\n"
    "except OSError: sys.exit(3)\n"
)


def run(*command, check=True):
    return subprocess.run(command, check=check, text=True, capture_output=True)


def reaches(container, target):
    code = run(
        "ip", "netns", "exec", container, sys.executable, "-c", CLIENT, target,
        check=False,
    ).returncode  # fmt: skip
    if code not in (0, 3):
        raise RuntimeError(f"probe from {container} failed to run")
    return code == 0


def container(name, bridge, network):
    run("ip", "link", "add", bridge, "type", "bridge")
    run("ip", "addr", "add", f"{network}.1/24", "dev", bridge)
    run("ip", "link", "set", bridge, "up")
    run("ip", "netns", "add", name)
    run("ip", "link", "add", f"v-{name}", "type", "veth", "peer", "name", "eth0", "netns", name)  # fmt: skip
    run("ip", "link", "set", f"v-{name}", "master", bridge, "up")
    run("ip", "-n", name, "addr", "add", f"{network}.2/24", "dev", "eth0")
    run("ip", "-n", name, "link", "set", "eth0", "up")
    run("ip", "-n", name, "route", "add", "default", "via", f"{network}.1")


def scenario(script):
    run("mount", "-t", "tmpfs", "tmpfs", "/run")
    Path("/proc/sys/net/ipv4/ip_forward").write_text("1")
    container("allowed", "br-clarus-aws", "172.30.1")
    container("denied", "br-clarus-app", "172.30.2")
    container("default", "docker0", "172.30.3")
    run("ip", "netns", "add", "metadata")
    run("ip", "link", "add", "v-meta", "type", "veth", "peer", "name", "eth0", "netns", "metadata")  # fmt: skip
    run("ip", "addr", "add", "169.254.169.1/24", "dev", "v-meta")
    run("ip", "link", "set", "v-meta", "up")
    for address in (METADATA, NEIGHBOUR):
        run("ip", "-n", "metadata", "addr", "add", f"{address}/24", "dev", "eth0")
    run("ip", "-n", "metadata", "link", "set", "eth0", "up")
    run("ip", "-n", "metadata", "route", "add", "default", "via", "169.254.169.1")
    server = subprocess.Popen(
        ["ip", "netns", "exec", "metadata", sys.executable, "-c", SERVER]
    )
    problems = []

    def expect(moment, authorized, others):
        for name, wanted in (
            ("allowed", authorized),
            ("denied", others),
            ("default", others),
        ):
            if reaches(name, METADATA) != wanted:
                problems.append(
                    f"IMDS_{'BLOCKED' if wanted else 'EXPOSED'}: {name} {moment}"
                )
            if not reaches(name, NEIGHBOUR):
                problems.append(f"IMDS_OVERREACH: {name} {moment}")

    def apply():
        result = run("sh", str(script), check=False)
        if result.returncode:
            problems.append(f"IMDS_SCRIPT: exit {result.returncode}")

    try:
        for _ in range(50):
            if reaches("allowed", METADATA):
                break
            time.sleep(0.1)
        # Without the filter every path must work, or a block would prove nothing.
        for name in ("allowed", "denied", "default"):
            if not (reaches(name, METADATA) and reaches(name, NEIGHBOUR)):
                raise RuntimeError("simulated topology is not connected")
        apply()  # ExecStartPre, before Docker creates its own chains.
        run("iptables", "-w", "-N", "DOCKER-USER", check=False)
        run("iptables", "-w", "-I", "FORWARD", "1", "-j", "DOCKER-USER")
        expect("before Docker starts containers", True, False)
        apply()  # ExecStartPost.
        rules = run("iptables", "-w", "-S").stdout
        apply()
        if run("iptables", "-w", "-S").stdout != rules:
            problems.append("IMDS_DUPLICATED: repeated execution changed the rules")
        expect("after a Docker restart", True, False)
        run("iptables", "-w", "-F", "DOCKER-USER")
        run("iptables", "-w", "-A", "DOCKER-USER", "-j", "RETURN")
        apply()
        expect("after the Docker chain is rebuilt", True, False)
    finally:
        server.kill()
    return problems


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--infra", type=Path, default=ROOT / "infra")
    parser.add_argument("--inside", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    script = (args.infra / "modules/host/imds-filter.sh").resolve()
    os.environ["PATH"] += ":/usr/sbin:/sbin"
    if args.inside:
        problems = sorted(set(scenario(script)))
        print("\n".join(problems) or "Metadata filter behaves as approved.")
        raise SystemExit(1 if problems else 0)
    if not all(shutil.which(tool) for tool in ("ip", "iptables", "unshare")):
        raise SystemExit("The metadata filter test requires iproute2 and iptables.")
    # Hosted Ubuntu runners restrict unprivileged user namespaces but allow
    # passwordless sudo. Both routes create the same isolated namespaces.
    probe = ("unshare", "-rnm", "ip", "link", "add", "probe", "type", "bridge")
    if run(*probe, check=False).returncode == 0:
        isolate = ["unshare", "-rnm"]
    elif run("sudo", "-n", "unshare", "-nm", "true", check=False).returncode == 0:
        isolate = ["sudo", "-n", "unshare", "-nm"]
    else:
        raise SystemExit("No isolated network namespace is available.")
    with tempfile.TemporaryDirectory(prefix="clarus-imds-") as tmp:
        # A copy keeps the script readable for the isolated user.
        copy = Path(tmp) / "infra/modules/host/imds-filter.sh"
        copy.parent.mkdir(parents=True)
        shutil.copyfile(script, copy)
        status = subprocess.run(
            [
                *isolate,
                sys.executable,
                str(Path(__file__).resolve()),
                "--inside",
                "--infra",
                f"{tmp}/infra",
            ],
            timeout=120,
        ).returncode
    raise SystemExit(status)


if __name__ == "__main__":
    main()
