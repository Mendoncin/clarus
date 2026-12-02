"""D-19: explicit Linux-only extension; the Windows/P1 policy is unchanged.

The host supervisor owns Docker authority. Children consume a read-only, hashed
attestation made after Docker inspection and corroborate their namespace/mounts.
No Docker socket or host PID namespace is exposed to the experiment.
"""

import hashlib
import ipaddress
import json
import os
import re
from pathlib import Path

from .systemic_support import require

PROFILE = "linux-prefork"


def mount_source(path):
    value = str(path).replace("\\", "/")
    for prefix in ("/run/desktop/mnt/host/", "/host_mnt/", "/mnt/"):
        if value.startswith(prefix) and re.match(r"[a-zA-Z]/", value[len(prefix) :]):
            tail = value[len(prefix) :]
            value = tail[0] + ":/" + tail[2:]
    return value.rstrip("/").casefold()


def validate_network(m, info):
    require(info["Id"] == m["network_id"], "Linux network immutable ID")
    require(info["Name"] == m["network_name"], "Linux network name")
    require(info["Driver"] == "bridge" and info["Internal"], "Linux internal bridge")
    labels = info.get("Labels") or {}
    require(labels.get("clarus.bk023.owner") == m["run"], "Linux network owner")
    require(labels.get("clarus.bk023.disposable") == "true", "Linux network disposable")
    require(
        set(info.get("Containers", {}))
        <= {m[k + "_id"] for k in ("pg", "redis", "worker")},
        "foreign network member",
    )


def validate_linux_container(m, kind, info):
    require(info["Id"] == m[kind + "_id"], "Linux immutable container ID")
    require(info["Name"] == f"/bk023-{kind}-{m['run']}", "Linux container name")
    labels = info["Config"].get("Labels") or {}
    require(labels.get("clarus.bk023.owner") == m["run"], "Linux owner label")
    require(labels.get("clarus.bk023.disposable") == "true", "Linux disposable label")
    require(labels.get("clarus.bk023.profile") == PROFILE, "Linux explicit profile")
    require(info["State"]["Running"], "Linux container running")
    host = info["HostConfig"]
    require(
        not host.get("Privileged") and not host.get("PidMode"),
        "Linux privilege/PID isolation",
    )
    require(host["NetworkMode"] == m["network_name"], "Linux exclusive network")
    networks = info["NetworkSettings"]["Networks"]
    require(set(networks) == {m["network_name"]}, "Linux extra network")
    require(
        networks[m["network_name"]]["NetworkID"] == m["network_id"], "Linux network ID"
    )
    require(not host.get("PortBindings"), "Linux no published ports")
    mounts = info.get("Mounts", [])
    if kind != "worker":
        image, destination = {
            "pg": ("pgvector/pgvector:pg18", "/var/lib/postgresql"),
            "redis": ("redis:7.4.11", "/data"),
        }[kind]
        require(info["Config"]["Image"] == image, "Linux service image")
        require(
            all(x["Type"] == "tmpfs" for x in mounts), "Linux service ephemeral mounts"
        )
        require(destination in (host.get("Tmpfs") or {}), "Linux tmpfs data")
    else:
        require(info["Image"] == m["image_id"], "Linux immutable worker image")
        require(info["Config"]["User"] == "10001:10001", "Linux unprivileged user")
        require(host.get("ReadonlyRootfs"), "Linux read-only rootfs")
        require("ALL" in (host.get("CapDrop") or []), "Linux capability drop")
        require(
            any(x.startswith("no-new-privileges") for x in host.get("SecurityOpt", [])),
            "Linux no-new-privileges",
        )
        bindings = {x["Destination"]: x for x in mounts if x["Type"] == "bind"}
        require(
            set(bindings) == {"/src/backend", "/run/bk023", "/run/bk023/manifest.json"},
            "Linux exact bind targets",
        )
        for target, source, writable in (
            ("/src/backend", m["code_root"], False),
            ("/run/bk023", m["host_root"], True),
            ("/run/bk023/manifest.json", m["host_root"] + "/manifest.json", False),
        ):
            bind = bindings[target]
            require(
                mount_source(bind["Source"]) == mount_source(source),
                "Linux bind source ownership",
            )
            require(bind["RW"] is writable, "Linux bind access")
        require(
            all(x["Type"] in {"bind", "tmpfs"} for x in mounts),
            "Linux unexpected mount",
        )


def resources_local(m):
    require(
        os.name == "posix" and m.get("profile") == PROFILE, "Linux profile/platform"
    )
    require(re.fullmatch(r"[a-f0-9]{32}", m.get("run", "")), "Linux run ownership")
    proof = Path(os.environ["BK023_MANIFEST"])
    require(proof == Path("/run/bk023/manifest.json"), "Linux proof location")
    require(
        hashlib.sha256(proof.read_bytes()).hexdigest()
        == os.environ.get("BK023_LINUX_PROOF"),
        "Linux proof digest",
    )
    require(
        Path("/etc/hostname").read_text().strip() == m["worker_id"][:12],
        "Linux actual container hostname/ID",
    )
    require(Path(m["root"]) == Path("/run/bk023"), "Linux root")
    root = Path(m["root"])
    require(
        (root / "owner").read_text() == m["run"] and not root.is_symlink(),
        "Linux directory owner",
    )
    mounts = {
        line.split()[4]: line.split()[5].split(",")
        for line in Path("/proc/self/mountinfo").read_text().splitlines()
    }
    require("ro" in mounts.get("/src/backend", []), "Linux code actually read-only")
    require("ro" in mounts.get(str(proof), []), "Linux proof actually read-only")
    require("ro" in mounts.get("/", []), "Linux actual read-only root")
    require(os.getuid() == 10001, "Linux actual UID")
    validate_network(m, m["attestation"]["network"])
    for kind in ("pg", "redis", "worker"):
        validate_linux_container(m, kind, m["attestation"][kind])
    expected = {
        "DB_HOST": m["pg_host"],
        "DB_PORT": "5432",
        "DB_USER": "bk023",
        "DB_PASSWORD": m["run"],
        "BK023_BROKER": f"redis://{m['redis_host']}:6379/0",
        "BK023_CACHE": f"redis://{m['redis_host']}:6379/1",
        "MEDIA_ROOT": "/run/bk023/media",
        "OPENAI_API_KEY": "bk023-synthetic-only",
        "BK023_QUEUE": m["queue"],
    }
    require(os.environ.get("DB_NAME") == "bk023", "Linux database identity")
    for key, value in expected.items():
        require(os.environ.get(key) == value, "Linux explicit " + key)
    require(
        (root / "media").is_dir() and not (root / "media").is_symlink(), "Linux media"
    )
    for kind in ("pg", "redis"):
        endpoint = m[kind + "_host"]
        require(ipaddress.ip_address(endpoint).is_private, "Linux private endpoint")
        actual = m["attestation"][kind]["NetworkSettings"]["Networks"][
            m["network_name"]
        ]["IPAddress"]
        require(actual == endpoint, "Linux endpoint ownership")
    return m


def configure_linux(path):
    require(os.name == "posix", "Linux configuration on non-Linux host")
    m = json.loads(Path(path).read_text())
    os.environ.update(
        BK023_MANIFEST=str(path),
        DB_HOST=m["pg_host"],
        DB_PORT="5432",
        DB_NAME="bk023",
        DB_USER="bk023",
        DB_PASSWORD=m["run"],
        MEDIA_ROOT="/run/bk023/media",
        OPENAI_API_KEY="bk023-synthetic-only",
        BK023_BROKER=f"redis://{m['redis_host']}:6379/0",
        BK023_CACHE=f"redis://{m['redis_host']}:6379/1",
        BK023_QUEUE=m["queue"],
        DJANGO_SETTINGS_MODULE="tests.systemic_linux_settings",
    )
    resources_local(m)
    return m


def allowed_network(m):
    resources_local(m)
    return {(m["pg_host"], 5432), (m["redis_host"], 6379)}


def process_identity(pid):
    stat = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    return {
        "pid": pid,
        "ppid": int(stat[1]),
        "pgid": os.getpgid(pid),
        "start_ticks": stat[19],
    }


def checked_kill(main, target, *, group=False):
    """Only called inside a freshly re-inspected owned container namespace."""
    import signal

    require(main["pid"] > 1 and target["pid"] > 1, "Linux PID safety")
    require(process_identity(main["pid"]) == main, "Linux principal PID identity/reuse")
    require(
        process_identity(target["pid"]) == target, "Linux target PID identity/reuse"
    )
    require(main["pgid"] == main["pid"], "Linux worker owns process group")
    require(target["pgid"] == main["pgid"], "Linux target group ownership")
    require(
        target["pid"] == main["pid"] if group else target["ppid"] == main["pid"],
        "Linux parent/child ownership",
    )
    if group:
        os.killpg(main["pgid"], signal.SIGKILL)
    else:
        os.kill(target["pid"], signal.SIGKILL)
