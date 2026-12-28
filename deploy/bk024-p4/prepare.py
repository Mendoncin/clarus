"""Generate synthetic TLS/ACL material under a fresh private /tmp directory."""

import hashlib
import os
import secrets
import shutil
import subprocess
import tempfile
from pathlib import Path

CONFIG = Path(__file__).with_name("valkey.conf")
# Exact command grants, scoped to the deployed key and Kombu channel prefixes.
# The worker also publishes index tasks and retries.
CONNECT = "ping client|setinfo client|setname"
PUBLISH = f"{CONNECT} lpush sadd smembers llen multi exec discard"
CONSUME = (
    "brpop rpop rpush srem watch unwatch hset hget hdel "
    "zadd zrem zrevrangebyscore set get del exists pexpire evalsha script|load "
    "subscribe unsubscribe psubscribe punsubscribe publish"
)
CACHE = f"{CONNECT} get set mget mset exists incrby expire del multi exec discard"


def openssl(*args, cwd):
    subprocess.run(
        ["openssl", *args], cwd=cwd, check=True, capture_output=True, timeout=30
    )


def user(name, password, commands, *, keys, channels="resetchannels", enabled=True):
    digest = hashlib.sha256(password.encode()).hexdigest()
    return (
        f"user {name} {'on' if enabled else 'off'} #{digest} {keys} {channels} "
        f"{' '.join('+' + command for command in commands.split())}\n"
    )


def prepare(root):
    openssl(
        "req",
        "-x509",
        "-newkey",
        "rsa:2048",
        "-nodes",
        "-days",
        "2",
        "-subj",
        "/CN=BK024 P4 synthetic CA",
        "-addext",
        "basicConstraints=critical,CA:TRUE,pathlen:0",
        "-addext",
        "keyUsage=critical,keyCertSign,cRLSign",
        "-keyout",
        "ca.key",
        "-out",
        "ca.pem",
        cwd=root,
    )
    passwords = {
        name: secrets.token_urlsafe(32)
        for name in (
            "producer",
            "worker",
            "throttle",
            "broker_probe",
            "cache_probe",
            "disabled",
        )
    }
    settings = {
        "CLARUS_P4_INPUT": str(root),
        "CLARUS_P4_UID": os.getuid(),
        "CLARUS_P4_GID": os.getgid(),
        "CLARUS_LOCAL_IMAGE": "clarus:bk024-p4",
    }
    (root / "cache-state").mkdir(mode=0o700)
    broker_keys = "~clarus:broker:*"
    for service, identities in {
        "broker": {
            "producer": (PUBLISH, broker_keys, "resetchannels"),
            "worker": (
                f"{PUBLISH} {CONSUME}",
                broker_keys,
                "&clarus:broker:/0.celery.pidbox "
                "&clarus:broker:/0.celeryev/worker.* "
                "&clarus:broker:/0.reply.celery.pidbox/*",
            ),
        },
        "cache": {"throttle": (CACHE, "~clarus:1:*", "resetchannels")},
    }.items():
        folder = root / service
        folder.mkdir(mode=0o700)
        openssl(
            "req",
            "-new",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-subj",
            f"/CN={service}",
            "-addext",
            f"subjectAltName=DNS:{service}",
            "-addext",
            "basicConstraints=critical,CA:FALSE",
            "-addext",
            "keyUsage=critical,digitalSignature,keyEncipherment",
            "-addext",
            "extendedKeyUsage=serverAuth",
            "-keyout",
            "server.key",
            "-out",
            "server.csr",
            cwd=folder,
        )
        openssl(
            "x509",
            "-req",
            "-in",
            "server.csr",
            "-CA",
            "../ca.pem",
            "-CAkey",
            "../ca.key",
            "-CAcreateserial",
            "-copy_extensions",
            "copy",
            "-days",
            "2",
            "-out",
            "server.pem",
            cwd=folder,
        )
        if service == "cache":
            openssl(
                "x509",
                "-req",
                "-in",
                "server.csr",
                "-CA",
                "../ca.pem",
                "-CAkey",
                "../ca.key",
                "-CAcreateserial",
                "-copy_extensions",
                "copy",
                "-days",
                "0",
                "-out",
                "expired.pem",
                cwd=folder,
            )
        shutil.copyfile(root / "ca.pem", folder / "ca.pem")
        shutil.copyfile(CONFIG, folder / "valkey.conf")
        acl = ["user default off resetpass resetkeys resetchannels -@all\n"]
        for name, (commands, keys, channels) in identities.items():
            acl.append(
                user(name, passwords[name], commands, keys=keys, channels=channels)
            )
            var = {"producer": "PRODUCER", "worker": "WORKER", "throttle": "CACHE"}[
                name
            ]
            settings[f"CLARUS_P4_{var}_URL"] = (
                f"rediss://{name}:{passwords[name]}@{service}:6379/0"
            )
        probe = f"{service}_probe"
        acl.append(
            user(
                probe,
                passwords[probe],
                f"{CONNECT} info config|get config|set acl|log acl|getuser "
                "set get del llen hlen hvals zcard scan exists ttl dbsize",
                keys="~*",
                channels="&*",
            )
        )
        acl.append(
            user(
                "disabled",
                passwords["disabled"],
                "ping",
                keys="resetkeys",
                enabled=False,
            )
        )
        (folder / "users.acl").write_text("".join(acl))
        settings[f"CLARUS_P4_{probe.upper()}_URL"] = (
            f"rediss://{probe}:{passwords[probe]}@{service}:6379/0"
        )
    settings["CLARUS_P4_DISABLED_PASSWORD"] = passwords["disabled"]
    (root / "compose.env").write_text(
        "".join(f"{name}={value}\n" for name, value in settings.items())
    )
    # Only the public CA is mounted into the non-root application containers.
    (root / "ca.pem").chmod(0o444)


if __name__ == "__main__":
    os.umask(0o077)
    directory = Path(tempfile.mkdtemp(prefix="clarus-bk024-p4-input.", dir="/tmp"))
    prepare(directory)
    print(directory)
