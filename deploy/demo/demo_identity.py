"""Identity and journal validation shared by the host operator and bootstrap."""

import hashlib
import hmac
import json
import os
import re
from pathlib import Path

STATE = Path("/state/demo-state.json")
TENANTS = {
    "universidade": ("matricula.txt", "calendario.txt", "regulamento.txt"),
    "empresa": ("beneficios.txt", "ferias.txt", "politicas.txt"),
}
STEPS = ("operator",) + tuple(
    f"{tenant}/{step}"
    for tenant, documents in TENANTS.items()
    for step in ("institution", "admin", "member", "assistant", *documents)
)
MISMATCH = (
    "DEMO_STATE_MISMATCH: banco, journal ou credenciais divergentes. "
    "Restaure os componentes da mesma instalação e consulte o runbook."
)


class StateMismatch(Exception):
    pass


def volume_generation(observed):
    """Persistent part of a live volume-directory observation."""
    return {
        "version": 2,
        "births": {name: proof[1] for name, proof in observed.items()},
    }


def matches_volume_generation(recorded, observed):
    if not isinstance(recorded, dict):
        return False
    if "version" in recorded:
        return type(recorded["version"]) is int and recorded == volume_generation(
            observed
        )
    # E2 originally stored [device, birth] under each volume name. The device
    # is historical information. The exact birth must still match for all volumes.
    return recorded.keys() == observed.keys() and all(
        isinstance(proof, list)
        and len(proof) == 2
        and type(proof[0]) is int
        and proof[0] >= 0
        and proof[1] == observed[name][1]
        for name, proof in recorded.items()
    )


def atomic_json(path, value):
    atomic_write(path, json.dumps(value, indent=1) + "\n")


def atomic_write(path, data, mode=0o600):
    tmp = path.with_suffix(path.suffix + ".new")
    # The only writer holds the project or journal lock. An interrupted write
    # can leave our staging file behind.
    tmp.unlink(missing_ok=True)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    with os.fdopen(fd, "w") as file:
        file.write(data)
        file.flush()
        os.fsync(file.fileno())
    tmp.replace(path)
    sync_directory(path.parent)


def sync_directory(path):
    fd = os.open(path, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def signature(installation, steps, secret):
    payload = json.dumps([installation, steps], sort_keys=True).encode()
    return hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()


def read_journal(path, installation, secret, *, legacy=False):
    try:
        if path.is_symlink():
            raise ValueError
        steps = json.loads(path.read_text())
        if not legacy:
            if steps.pop("_installation") != installation:
                raise ValueError
            recorded = steps.pop("_signature")
            if not hmac.compare_digest(
                recorded, signature(installation, steps, secret)
            ):
                raise ValueError
        if tuple(steps) != STEPS[: len(steps)]:
            raise ValueError
        for key, row in steps.items():
            if key == "operator" or key.endswith(("/admin", "/member")):
                tenant, _, role = key.partition("/")
                email = f"{role}@{tenant}.example" if role else "operador@demo.example"
                if row != {"email": email}:
                    raise ValueError
            elif (
                type(row["id"]) is not int
                or row["id"] <= 0
                or (
                    key.endswith("/assistant")
                    and not re.fullmatch(r"[0-9a-f-]{36}", row["public_id"])
                )
            ):
                raise ValueError
        return steps
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise StateMismatch(MISMATCH) from None


def write_journal(path, installation, steps, secret):
    data = {
        "_installation": installation,
        "_signature": signature(installation, steps, secret),
    }
    data.update(steps)
    # The host and the read-only external widget page need the public seed IDs.
    atomic_write(path, json.dumps(data, indent=1) + "\n", mode=0o644)
