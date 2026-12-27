#!/usr/bin/python3
"""Coordinate a Clarus deploy and persist its authorized recovery path."""

import argparse
import os
import secrets
import signal
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

sys.dont_write_bytecode = True

from artifact import (  # noqa: E402
    hex_value,
    json_bytes,
    load_json,
    read_release,
    sha,
    sync_directory,
)

PENDING = {"stopping", "prepared", "deploying"}


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Refused(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise Refused(message)


def terminal_confirm(literal):
    """Keep the controlling terminal independent of the private owner input."""
    try:
        with open("/dev/tty", "r", encoding="utf-8") as answer:
            with open("/dev/tty", "w", encoding="utf-8") as prompt:
                prompt.write(f"Type {literal} to continue: ")
            return answer.readline().rstrip("\n") == literal
    except (OSError, UnicodeError):
        raise Refused(
            "operator confirmation requires a readable controlling terminal"
        ) from None


def evidence_window(proof):
    verified = datetime.fromisoformat(proof["verified_at"])
    expires = datetime.fromisoformat(proof["expires_at"])
    require(
        verified.tzinfo is not None
        and expires.tzinfo is not None
        and verified <= datetime.now(timezone.utc)
        and expires > verified,
        "invalid backup evidence validity window",
    )
    return expires


class Store:
    def __init__(self, path):
        self.path = path

    def read(self):
        if self.path.is_symlink():
            raise Refused("invalid plan path")
        try:
            plan = load_json(self.path.read_bytes())
        except FileNotFoundError:
            return None
        require(isinstance(plan, dict), "invalid persisted plan")
        seal = plan.pop("integrity", None)
        require(seal == sha(json_bytes(plan)), "persisted plan integrity mismatch")
        require(plan["phase"] in PENDING | {"completed"}, "unknown deploy phase")
        return plan

    def write(self, plan):
        data = json_bytes({**plan, "integrity": sha(json_bytes(plan))})
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=self.path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            try:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
                os.replace(temporary, self.path)
                sync_directory(self.path.parent)
            finally:
                temporary.unlink(missing_ok=True)


def schema_matches(current, original, target):
    """Permit only recorded forward progress towards the same migration graph."""
    applied, pending = current["applied"], current["pending"]
    before, expected = original["applied"], original["pending"]
    require(
        all(
            isinstance(rows, list) and len(rows) == len(set(rows))
            for rows in (applied, pending, before, expected)
        )
        and set(before) <= set(applied)
        and set(applied) | set(pending) == target
        and not set(applied).intersection(pending)
        and set(before) | set(expected) == target
        and not set(before).intersection(expected)
        and len(pending) <= len(expected)
        and pending == expected[len(expected) - len(pending) :],
        "migration graph diverges from the authorized forward plan",
    )


class Operator:
    def __init__(self, host, store, reference, manifest, confirm):
        self.host = host
        self.store = store
        self.target = {
            "manifest_sha256": reference,
            "image": manifest["image"],
            "files": manifest["bundle"]["files"],
        }
        self.migrations = set(manifest["migrations"])
        self.confirm = confirm

    def stop(self, plan):
        result = self.host.stop()
        plan["stop"] = result
        self.store.write(plan)
        require(result == "stopped", "services or ingress stop: " + result)

    def validate_backup(self, plan, proof):
        require(
            proof["identity"] == plan["identity"]
            and proof["source"] == plan["source"]
            and proof["operation"] == plan["operation"]
            and isinstance(proof["database_point"], str)
            and bool(proof["database_point"])
            and hex_value(proof["document_inventory"])
            and hex_value(proof["evidence_sha256"])
            and proof["verified"] is True
            and proof["restorable"] is True,
            "backup evidence is invalid or does not cover this stopped origin",
        )
        return evidence_window(proof)

    def get_backup(self, plan, *, first=False):
        proof = self.host.backup(plan)
        require(
            datetime.now(timezone.utc) < self.validate_backup(plan, proof),
            "backup evidence expired",
        )
        if not first:
            require(proof == plan["backup"], "backup evidence changed")
        return proof

    def revalidate_backup(self, plan, schema):
        original = plan["backup"]
        challenge = {
            "nonce": secrets.token_hex(16),
            "original_sha256": sha(json_bytes(original)),
            "identity": plan["identity"],
            "source": original["source"],
            "operation": plan["operation"],
            "database_point": original["database_point"],
            "document_inventory": original["document_inventory"],
            "manifest_sha256": self.target["manifest_sha256"],
            "schema_sha256": sha(json_bytes(schema)),
        }
        message = (
            "original backup revalidation refused; use the explicit recovery procedure"
        )
        try:
            proof = self.host.revalidate_backup(plan, schema, challenge)
            require(
                proof["binding"] == challenge
                and hex_value(proof["evidence_sha256"])
                and all(
                    proof[key] is True
                    for key in ("available", "integrity_verified", "eligible")
                ),
                message,
            )
            expires = evidence_window(proof)
            require(datetime.now(timezone.utc) < expires, message)
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
            raise Refused(message) from None
        literal = (
            f"REVALIDATE {plan['identity']['environment']} {self.target['image']} "
            f"{plan['operation']} {sha(json_bytes(proof))}"
        )
        require(self.confirm(literal), "backup revalidation authorization refused")
        self.stop(plan)
        require(
            self.host.schema() == schema, "schema changed during backup revalidation"
        )
        require(datetime.now(timezone.utc) < expires, message)
        plan.setdefault("backup_revalidations", []).append(
            {"proof": proof, "authorized_at": timestamp()}
        )
        self.store.write(plan)

    def authorize(self, command, identity):
        literal = f"{command} {identity['environment']} {self.target['image']}"
        require(self.confirm(literal), "operator confirmation refused")

    def execute(self, action, operation=None):
        identity = self.host.identity()
        previous = self.store.read()
        plan = previous
        pending = plan and plan["phase"] in PENDING
        if action == "deploy":
            require(not pending, "pending plan requires resume or cancel")
        else:
            require(pending, "no pending operation")
            require(
                plan["identity"] == identity and plan["target"] == self.target,
                "environment, volume, configuration or target changed",
            )
        self.host.verify()
        if action == "cancel":
            require(
                plan["phase"] in {"stopping", "prepared"},
                "rollback prohibited after deploying",
            )
            self.host.preflight(plan, cancel=True)
            self.authorize("CANCEL", identity)
            self.stop(plan)
            require(
                self.host.schema() == plan["origin_schema"], "origin schema changed"
            )
            if "source" in plan:
                require(
                    self.host.source(plan) == plan["source"],
                    "origin changed; cancel refused",
                )
            require(
                self.host.origin_compatible(plan),
                "origin restart has not been qualified",
            )
            plan.update(
                phase="completed",
                outcome="cancelled",
                active=plan["origin"],
                handoff={},
            )
            self.store.write(plan)
            return plan["origin"] is not None or plan["origin_present"]

        if action == "deploy":
            origin = previous.get("active") if previous else None
            require(hex_value(operation, 32), "invalid recovery operation ID")
            require(
                not previous or previous.get("operation") != operation,
                "recovery operation ID already used",
            )
            plan = {
                "identity": identity,
                "target": self.target,
                "origin": origin,
                "operation": operation,
                "phase": "stopping",
                "authorized_at": timestamp(),
            }
            plan["origin_present"] = self.host.preflight(plan)
            require(type(plan["origin_present"]) is bool, "unknown origin")
            plan["origin_schema"] = self.host.schema()
            schema_matches(
                plan["origin_schema"], plan["origin_schema"], self.migrations
            )
            self.authorize("UPGRADE", identity)
            self.host.install()
            self.store.write(plan)
        else:
            self.host.preflight(plan)
            self.authorize("RESUME", identity)
            self.host.install()

        self.stop(plan)
        if plan["phase"] == "stopping":
            plan["queue"] = self.host.queue()
            require(
                set(plan["queue"]) == {"queued", "unacked", "unacked_index"}
                and all(type(n) is int and n >= 0 for n in plan["queue"].values()),
                "unknown broker state",
            )
            # The broker-only count closes again before the backup point.
            self.stop(plan)
            require(
                self.host.schema() == plan["origin_schema"],
                "origin schema changed during shutdown",
            )
            plan["source"] = self.host.source(plan)
            require(hex_value(plan["source"]), "unknown stopped source identity")
            plan["backup"] = self.get_backup(plan, first=True)
            plan["phase"] = "prepared"
            self.store.write(plan)

        expires = self.validate_backup(plan, plan["backup"])
        if plan["phase"] == "prepared" or datetime.now(timezone.utc) < expires:
            self.get_backup(plan)
        current = self.host.schema()
        schema_matches(current, plan["origin_schema"], self.migrations)
        if plan["phase"] == "prepared":
            require(
                current == plan["origin_schema"]
                and self.host.source(plan) == plan["source"],
                "origin changed after backup; fresh evidence is required",
            )
        else:
            writers_may_have_run = plan.get(
                "runtime_started", plan.get("step") in {"runtime", "ingress"}
            )
            if current == plan["origin_schema"] and not writers_may_have_run:
                require(
                    self.host.source(plan) == plan["source"],
                    "origin changed before the migration",
                )
            require(
                self.host.forward_compatible(plan, current),
                "migration continuation is unverified",
            )

        if datetime.now(timezone.utc) >= expires:
            require(
                plan["phase"] == "deploying", "backup evidence expired before deploying"
            )
            self.revalidate_backup(plan, current)

        if plan["phase"] != "deploying" or current["pending"]:
            plan.update(
                phase="deploying",
                step="migration",
                migration_attempted=bool(current["pending"]),
            )
            self.store.write(plan)
        # The lock, persisted deploying state and successful stop proof all
        # precede the first possible owner migration.
        if current["pending"]:
            self.host.migrate()
        after = self.host.schema()
        schema_matches(after, plan["origin_schema"], self.migrations)
        require(not after["pending"], "migrations still pending")

        plan["step"] = "grants"
        self.store.write(plan)
        self.host.grants()
        self.host.verify_grants()
        self.host.migrate_check()
        plan["step"] = "readiness"
        self.store.write(plan)
        self.host.health_before_start()
        plan.update(step="runtime", runtime_started=True)
        self.store.write(plan)
        self.host.start_internal()
        self.host.verify_internal()
        plan["step"] = "ingress"
        self.store.write(plan)
        try:
            self.host.start_ingress()
            self.host.smoke(plan)
            handoff = self.host.handoff()
            plan.update(
                phase="completed",
                active=self.target,
                outcome="deployed",
                handoff=handoff,
                completed_at=timestamp(),
            )
            self.store.write(plan)
        except (Exception, KeyboardInterrupt):
            # An ordinary failure closes the ingress. SIGKILL can still leave
            # a live target; a resume starts by proving another ordered stop.
            self.host.close_ingress()
            raise
        return True


def main():
    # Imported here so the state machine has no implicit host dependencies.
    from host import Host, HostError, host_lock

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("deploy", "resume", "cancel"))
    parser.add_argument("release", type=Path)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument(
        "--operation", help="32 lowercase hex digits identifying the recovery operation"
    )
    args = parser.parse_args()
    os.umask(0o077)

    def interrupt(_signum, _frame):
        # A lost session can deliver SIGHUP twice. The second one must not
        # interrupt the cleanup that closes the ingress.
        for name in (signal.SIGHUP, signal.SIGTERM):
            signal.signal(name, signal.SIG_IGN)
        raise KeyboardInterrupt

    for signum in (signal.SIGHUP, signal.SIGTERM):
        signal.signal(signum, interrupt)

    try:
        require(os.geteuid() == 0, "host operator privileges required")
        with host_lock():
            manifest, files = read_release(args.release, args.manifest_sha256)
            host = Host(args.manifest_sha256, manifest, files, sys.stdin)
            try:
                deploy = Operator(
                    host,
                    Store(host.plan),
                    args.manifest_sha256,
                    manifest,
                    terminal_confirm,
                )
                start_unit = deploy.execute(args.action, args.operation)
                if start_unit:
                    # Queue the start under the lock, with execution after release.
                    host.supervise()
            finally:
                host.close()
    except (Refused, HostError) as error:
        parser.exit(1, f"Deploy refused: {error}\n")
    except KeyboardInterrupt:
        parser.exit(
            130, "Deploy interrupted. Check the persisted state before resuming.\n"
        )
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        EOFError,
        subprocess.SubprocessError,
    ):
        parser.exit(
            1, "Deploy refused or interrupted. Check the protected plan and probes.\n"
        )
    print("Deploy state recorded")


if __name__ == "__main__":
    main()
