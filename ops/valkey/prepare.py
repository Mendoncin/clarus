"""Prepare private Valkey inputs in a fresh runtime generation."""

import hashlib
import os
import shutil
import subprocess
from pathlib import Path

CONFIG = Path(__file__).with_name("valkey.conf")
# Exact command grants, scoped to the deployed key and Kombu channel prefixes.
# The worker also publishes index tasks and retries.
CONNECT = "ping client|setinfo client|setname"
PUBLISH = f"{CONNECT} lpush sadd smembers llen multi exec discard"
CONSUME = (
    "brpop rpop rpush srem watch unwatch hset hget hdel hlen "
    "zadd zrem zcard zrevrangebyscore set get del exists pexpire evalsha script|load "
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


def prepare(root, passwords, *, uid=999, gid=999):
    openssl(
        "req",
        "-x509",
        "-newkey",
        "rsa:2048",
        "-nodes",
        "-days",
        "365",
        "-subj",
        "/CN=Clarus private Valkey CA",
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
            "365",
            "-out",
            "server.pem",
            cwd=folder,
        )
        shutil.copyfile(root / "ca.pem", folder / "ca.pem")
        config = (
            CONFIG.read_text() + f"maxmemory {32 if service == 'broker' else 24}mb\n"
        )
        (folder / "valkey.conf").write_text(config)
        acl = ["user default off resetpass resetkeys resetchannels -@all\n"]
        for name, (commands, keys, channels) in identities.items():
            acl.append(
                user(name, passwords[name], commands, keys=keys, channels=channels)
            )
        (folder / "users.acl").write_text("".join(acl))
        (folder / "server.csr").unlink()
        for path in folder.iterdir():
            path.chmod(0o400)
            os.chown(path, uid, gid)
        os.chown(folder, uid, gid)
    (root / "ca.key").unlink()
    (root / "ca.srl").unlink()
    (root / "ca.pem").chmod(0o444)
