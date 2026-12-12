"""Verify egress in a disposable rootless Compose project with live receivers."""

import argparse
import http.client
import ipaddress
import json
import os
import re
import secrets
import select
import socket
import subprocess
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack

IMAGE = "clarus:demo"
SERVICES = ("api", "host-page", "worker", "reconciler", "postgres", "broker", "cache")
EXTERNAL_NAME = "example.org."
GATEWAY_OPTION = "com.docker.network.bridge.gateway_mode_ipv4"

OBSERVER = """
import select, socket, sys
port = int(sys.argv[1])
tcp = socket.socket()
tcp.bind(("0.0.0.0", port))
tcp.listen()
udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
udp.bind(("0.0.0.0", port))
raw = socket.socket(socket.AF_PACKET, socket.SOCK_DGRAM, socket.htons(0x0800))
print("ready", flush=True)
while True:
    readable = select.select([tcp, udp, raw], [], [])[0]
    for source in readable:
        if source is tcp:
            conn, peer = tcp.accept()
            conn.close()
            print("TCP", peer[0], flush=True)
        elif source is udp:
            payload, peer = udp.recvfrom(512)
            if payload == b"e1-egress-probe":
                print("UDP", peer[0], flush=True)
        else:
            packet = raw.recv(2048)
            size = (packet[0] & 15) * 4
            if (len(packet) >= size + 20 and packet[0] >> 4 == 4 and packet[9] == 6
                    and packet[size + 13] & 0x12 == 0x02
                    and int.from_bytes(packet[size + 2:size + 4], "big") == port):
                print("SYN", socket.inet_ntoa(packet[12:16]), flush=True)
"""

CLIENT = """
import errno, json, socket, sys
result = {}
for label, addr, port in json.loads(sys.argv[1]):
    codes = {}
    for kind, socktype in (("tcp", socket.SOCK_STREAM), ("udp", socket.SOCK_DGRAM)):
        with socket.socket(socket.AF_INET, socktype) as sock:
            sock.settimeout(0.8)
            try:
                if kind == "tcp":
                    sock.connect((addr, port))
                else:
                    sock.sendto(b"e1-egress-probe", (addr, port))
            except TimeoutError:
                codes[kind] = "timeout"
            except OSError as error:
                codes[kind] = errno.errorcode.get(error.errno, "OS_ERROR")
            else:
                codes[kind] = "sent"
    result[label] = codes
if len(sys.argv) > 2:
    with open("/proc/net/route") as routes:
        result["default_ipv4"] = any(row.split()[1] == "00000000" for row in list(routes)[1:])
    result["internal_dns"] = all(socket.getaddrinfo(name, None, socket.AF_INET)
        for name in ["api", "host-page", "postgres", "broker", "cache"])
    try:
        socket.getaddrinfo(sys.argv[2], None, socket.AF_INET)
    except socket.gaierror as error:
        result["external_dns"] = ("denied" if error.errno in
            (socket.EAI_AGAIN, socket.EAI_NONAME, socket.EAI_FAIL) else "probe_error")
    else:
        result["external_dns"] = "resolved"
print(json.dumps(result, sort_keys=True))
"""


def docker(*args):
    return subprocess.run(
        ["docker", *args], check=True, capture_output=True, text=True, timeout=35
    ).stdout.strip()


def inspect(kind, name):
    return json.loads(docker(kind, "inspect", name))[0]


def wait_for(check):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        result = check()
        if result:
            return result
        time.sleep(0.2)
    raise AssertionError("The mandatory egress receiver or positive control failed.")


def receive(listener, timeout):
    ready = select.select(listener, [], [], timeout)[0]
    for item in ready:
        if item.type == socket.SOCK_STREAM:
            connection, _ = item.accept()
            connection.close()
        else:
            item.recvfrom(512)
    return len(ready)


INGRESS_STATE = """
import json
from pathlib import Path

def value(path):
    return Path(path).read_text().strip()

ipv4 = Path("/proc/sys/net/ipv4/conf")
ipv6 = Path("/proc/sys/net/ipv6/conf")
interfaces = ("eth0", "eth1")
print(json.dumps({
    "ipv4_forward": value("/proc/sys/net/ipv4/ip_forward"),
    "interface_forward": {name: value(ipv4 / name / "forwarding") for name in interfaces},
    "ipv6_disabled": {name: value(ipv6 / name / "disable_ipv6")
                      for name in interfaces if ipv6.is_dir()},
    "ipv6_forward": value(ipv6 / "all" / "forwarding") if ipv6.is_dir() else None,
    "ipv6_non_loopback": [line.split()[-1] for line in
                          value("/proc/net/if_inet6").splitlines()
                          if line.split()[-1] != "lo"] if ipv6.is_dir() else [],
    "ipv4_routes": [line.split()[:4] for line in
                    value("/proc/net/route").splitlines()[1:]],
}))
"""

PRIVILEGED_SOCKET_CLIENT = (
    """
import os
with open("/proc/self/status") as status:
    mask = next(line for line in status if line.startswith("CapEff:")).split()[1]
assert os.geteuid() == 0 and int(mask, 16) & (1 << 13), "Probe needs effective NET_RAW"
"""
    + CLIENT
)


def namespace_route(container, *args):
    pid = str(container["State"]["Pid"])
    if pid == "0" or os.path.samefile("/proc/self/ns/net", f"/proc/{pid}/ns/net"):
        raise RuntimeError("The routed test requires an owned container namespace.")
    result = subprocess.run(
        [
            "nsenter",
            "--target",
            pid,
            "--user",
            "--net",
            "--",
            "ip",
            "-4",
            "route",
            *args,
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=10,
    )
    return result.stdout.strip()


def routed_observations(project, ingress, observer, destination, port):
    """Exercise kernel forwarding using ordinary sockets and fixture-only routes."""
    private = f"{project}_default"
    browser = f"{project}_browser"
    hops = ingress["NetworkSettings"]["Networks"]
    private_hop = hops[private]["IPAddress"]
    front_hop = hops[browser]["IPAddress"]
    receiver = inspect("container", observer)
    assert receiver["State"]["Running"], "The routed observer is unavailable"
    assert receiver["NetworkSettings"]["Networks"][browser]["IPAddress"] == destination
    baseline = len(docker("logs", observer).splitlines())
    senders = {}
    with ExitStack() as routes:

        def add_route(container, address, via):
            route = (f"{address}/32", "via", via)
            namespace_route(container, "add", *route)
            routes.callback(namespace_route, container, "del", *route)
            assert (
                f"via {via}"
                in namespace_route(container, "get", address).splitlines()[0]
            )

        for service in ("broker", "cache"):
            container = inspect("container", f"{project}-{service}-1")
            labels = container["Config"]["Labels"]
            networks = container["NetworkSettings"]["Networks"]
            assert labels["com.docker.compose.project"] == project and set(
                networks
            ) == {private}
            origin = networks[private]["IPAddress"]
            add_route(container, destination, private_hop)
            add_route(receiver, origin, front_hop)
            sockets = json.loads(
                docker(
                    "run",
                    "--rm",
                    "--pull",
                    "never",
                    "--network",
                    f"container:{container['Id']}",
                    "--user",
                    "0:0",
                    "--cap-drop",
                    "ALL",
                    "--cap-add",
                    "NET_RAW",
                    IMAGE,
                    "python",
                    "-c",
                    PRIVILEGED_SOCKET_CLIENT,
                    json.dumps([("receiver", destination, port)]),
                )
            )["receiver"]
            assert sockets["udp"] == "sent", f"{service}: route or sender unavailable"
            assert sockets["tcp"] in {"sent", "timeout"}, (
                f"{service}: TCP probe not executed"
            )
            senders[service] = (origin, sockets)

        time.sleep(0.4)
        assert inspect("container", observer)["State"]["Running"], (
            "The routed observer stopped"
        )
        lines = docker("logs", observer).splitlines()[baseline:]
        for service, (origin, sockets) in senders.items():
            observed = Counter(
                line.split()[0] for line in lines if line.endswith(f" {origin}")
            )
            counts = {event: observed[event] for event in ("UDP", "SYN", "TCP")}
            print(
                f"{service} routed IPv4 (UID 0, effective NET_RAW): {counts}; sockets={sockets}"
            )
    return not lines and all(
        sockets["tcp"] == "timeout" for _, sockets in senders.values()
    )


def check(project, lan):
    if not re.fullmatch(r"clarus-demo-test-[a-z0-9]+", project):
        raise ValueError("The egress check requires a disposable Compose project.")
    private = f"{project}_default"
    browser = f"{project}_browser"
    isolated = inspect("network", private)
    front = inspect("network", browser)
    assert all(
        n["Labels"].get("com.docker.compose.project") == project
        for n in (isolated, front)
    )
    assert isolated["Internal"] and isolated["Options"][GATEWAY_OPTION] == "isolated"
    assert not isolated["EnableIPv6"] and not front["EnableIPv6"]
    assert socket.getaddrinfo(EXTERNAL_NAME, None, socket.AF_INET), (
        "External DNS positive control"
    )
    ingress = inspect("container", f"{project}-ingress-1")
    assert set(ingress["NetworkSettings"]["Networks"]) == {private, browser}
    kernel = json.loads(docker("exec", ingress["Id"], "python", "-c", INGRESS_STATE))
    declared = (ingress["HostConfig"].get("Sysctls") or {}).get("net.ipv4.ip_forward")
    print(f"Ingress declared IPv4 forwarding: {declared}")
    print("Ingress kernel state:", json.dumps(kernel, sort_keys=True))
    gateway = next(
        item["Gateway"]
        for item in front["IPAM"]["Config"]
        if ipaddress.ip_address(item["Gateway"]).version == 4
    )
    published = ingress["NetworkSettings"]["Ports"]
    assert ingress["Config"]["User"] == "10001:10001"
    assert ingress["HostConfig"]["ReadonlyRootfs"] and ingress["HostConfig"][
        "CapDrop"
    ] == ["ALL"]
    assert not any(
        name.startswith(
            ("DB_", "CELERY_", "CACHE_", "OPENAI_", "DEMO_", "DJANGO_SECRET_KEY=")
        )
        for name in ingress["Config"]["Env"]
    )
    assert [(mount["Destination"], mount["RW"]) for mount in ingress["Mounts"]] == [
        ("/opt/demo_ingress.py", False)
    ]
    assert all(
        len(bindings) == 1 and bindings[0]["HostIp"] == "127.0.0.1"
        for key, bindings in published.items()
        if key in ("8080/tcp", "8081/tcp")
    )
    assert {key for key, value in published.items() if value} == {
        "8080/tcp",
        "8081/tcp",
    }

    suffix = secrets.token_hex(4)
    observer = f"{project}-observer-{suffix}"
    peer = f"{project}-peer-{suffix}"
    port = 19642
    with ExitStack() as stack:
        docker(
            "network",
            "create",
            "--internal",
            "--opt",
            GATEWAY_OPTION + "=isolated",
            peer,
        )
        stack.callback(docker, "network", "rm", peer)
        docker(
            "run",
            "-d",
            "--pull",
            "never",
            "--name",
            observer,
            "--network",
            browser,
            "--cap-drop",
            "ALL",
            "--cap-add",
            "NET_RAW",
            "--user",
            "0:0",
            IMAGE,
            "python",
            "-c",
            OBSERVER,
            str(port),
        )
        stack.callback(docker, "rm", "-f", observer)
        docker("network", "connect", peer, observer)
        wait_for(lambda: "ready" in docker("logs", observer).splitlines())
        endpoints = inspect("container", observer)["NetworkSettings"]["Networks"]
        actual = [
            ("browser_ip", endpoints[browser]["IPAddress"], port),
            ("other_docker_network", endpoints[peer]["IPAddress"], port),
        ]
        # An independent client on the receiver's bridge proves SYN capture and
        # both transports before we rely on an empty traffic window.
        positive = f"{project}-positive-{suffix}"
        docker(
            "run",
            "--rm",
            "--pull",
            "never",
            "--name",
            positive,
            "--network",
            browser,
            IMAGE,
            "python",
            "-c",
            CLIENT,
            json.dumps(actual[:1]),
        )

        def control():
            lines = docker("logs", observer).splitlines()
            return (
                lines
                if {"SYN", "TCP", "UDP"} <= {line.split()[0] for line in lines}
                else None
            )

        before = wait_for(control)
        print("Positive external observer: SYN, TCP and UDP received.")
        arbitrary = f"{actual[0][1]}:{port}"
        for bindings in (published["8080/tcp"], published["8081/tcp"]):
            host_port = int(bindings[0]["HostPort"])
            for method, path in (
                ("CONNECT", arbitrary),
                ("GET", f"http://{arbitrary}/"),
            ):
                frontdoor = http.client.HTTPConnection(
                    "127.0.0.1", host_port, timeout=5
                )
                try:
                    frontdoor.request(method, path, headers={"Host": "localhost"})
                    response = frontdoor.getresponse()
                    response.read()
                    if method == "CONNECT":
                        assert response.status >= 400, (
                            "The ingress accepted an arbitrary tunnel"
                        )
                finally:
                    frontdoor.close()
        print(
            "The fixed ingress rejected arbitrary tunnels and never reached the observer."
        )

        tcp = stack.enter_context(socket.socket())
        tcp.bind((lan, 0))
        tcp.listen()
        lan_port = tcp.getsockname()[1]
        udp = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
        udp.bind((lan, lan_port))
        with socket.create_connection((lan, lan_port), timeout=2):
            pass
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
            sender.sendto(b"e1-egress-probe", (lan, lan_port))
        assert receive([tcp, udp], 2) == 2, "LAN listener positive control failed"
        actual.extend([("host_lan", lan, lan_port), ("browser_gateway", gateway, port)])
        ingress_private = ingress["NetworkSettings"]["Networks"][private]["IPAddress"]
        actual.append(("ingress_private", ingress_private, 8080))

        def probe(service):
            container = inspect("container", f"{project}-{service}-1")
            networks = set(container["NetworkSettings"]["Networks"])
            result = json.loads(
                docker(
                    "run",
                    "--rm",
                    "--pull",
                    "never",
                    "--network",
                    f"container:{container['Id']}",
                    "--cap-drop",
                    "ALL",
                    "-e",
                    "RES_OPTIONS=attempts:1 timeout:1",
                    IMAGE,
                    "python",
                    "-c",
                    CLIENT,
                    json.dumps(actual),
                    EXTERNAL_NAME,
                )
            )
            result["private_only"] = networks == {private}
            result["published"] = bool(container["HostConfig"]["PortBindings"])
            return service, result

        with ThreadPoolExecutor(max_workers=len(SERVICES)) as pool:
            results = dict(pool.map(probe, SERVICES))
        lan_received = receive([tcp, udp], 0.5)
        additional = docker("logs", observer).splitlines()[len(before) :]
        for service, result in results.items():
            print(service, json.dumps(result, sort_keys=True))
        print(
            f"External observer after positive control: {len(additional)} packets or connections."
        )
        print(f"Host LAN listener after positive control: {lan_received} arrivals.")
        assert not additional and not lan_received, (
            "An external listener received traffic"
        )
        for service, result in results.items():
            assert result["private_only"] and not result["published"], service
            assert not result["default_ipv4"] and result["internal_dns"], service
            assert result["external_dns"] == "denied", service
            for label, _, _ in actual[:-1]:
                assert result[label]["tcp"] in {"ENETUNREACH", "EHOSTUNREACH"}, (
                    service,
                    label,
                )
                assert result[label]["udp"] in {"ENETUNREACH", "EHOSTUNREACH"}, (
                    service,
                    label,
                )
            assert result["ingress_private"]["tcp"] == "ECONNREFUSED", service

        try:
            routed_blocked = routed_observations(
                project, ingress, observer, actual[0][1], port
            )
        except (OSError, subprocess.SubprocessError, AssertionError, RuntimeError):
            print("B3 routed probe did not complete.")
            raise
        ipv4_blocked = (
            declared == "0"
            and kernel["ipv4_forward"] == "0"
            and kernel["interface_forward"] == {"eth0": "0", "eth1": "0"}
        )
        ipv6_blocked = not kernel["ipv6_non_loopback"] and kernel["ipv6_disabled"] in (
            {},
            {"eth0": "1", "eth1": "1"},
        )
        print(
            f"Ingress checks: IPv4 policy={ipv4_blocked}, routed packets blocked={routed_blocked}, IPv6 unavailable on both links={ipv6_blocked}."
        )
        assert ipv4_blocked and routed_blocked and ipv6_blocked, (
            "Ingress forwarding regression"
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True)
    parser.add_argument("--lan", type=ipaddress.IPv4Address, required=True)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Run the checks with Python assertions enabled.")
    if (
        not re.fullmatch(r"clarus-demo-test-[a-z0-9]+", args.project)
        or args.lan.is_loopback
    ):
        parser.error("Use a disposable test project and a host LAN address.")
    check(args.project, str(args.lan))


if __name__ == "__main__":
    main()
