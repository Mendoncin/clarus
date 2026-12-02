"""D-18/D-19 supervisor. Only owned Docker namespaces receive destructive signals."""

import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

from .systemic_linux_support import validate_linux_container, validate_network
from .systemic_support import require

REPO = Path(__file__).resolve().parents[2]
LOCAL = REPO / "docs/bk-023-evidence/local-only"
PUBLIC = REPO / "docs/bk-023-evidence/p2-remediation"


def docker(*args, timeout=35):
    result = subprocess.run(
        ["docker", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    require(result.returncode == 0, "Linux Docker operation: " + result.stderr[-1500:])
    return result.stdout.strip()


def json_file(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, PermissionError):
        return None


def prepare_image():
    """Explicit preparation only; behavioral experiments never install packages."""
    if (LOCAL / "linux-build.json").exists():
        return  # main() still verifies ownership and the actual image below
    run = uuid.uuid4().hex
    root = Path(tempfile.gettempdir()) / ("clarus-bk023-build-" + run)
    root.mkdir()
    (root / "owner").write_text(run)
    for name in ("requirements.txt", "requirements-dev.txt"):
        shutil.copyfile(REPO / name, root / name)
    shutil.copyfile(
        REPO / "backend/tests/systemic_linux/Dockerfile", root / "Dockerfile"
    )
    build = {"root": str(root), "run": run, "image": "bk023-prefork-runtime:" + run}
    LOCAL.mkdir(parents=True, exist_ok=True)
    (LOCAL / "linux-build.json").write_text(json.dumps(build), encoding="utf-8")
    docker(
        "build",
        "--label",
        "clarus.bk023.owner=" + run,
        "--label",
        "clarus.bk023.disposable=true",
        "-t",
        build["image"],
        str(root),
        timeout=600,
    )


def wait(predicate, stage, seconds=60):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(0.2)  # bounded polling; no scheduling assumptions
    raise AssertionError("ENV prefork supervisor deadline: " + stage)


class Experiment:
    def __init__(self, name, image):
        run = uuid.uuid4().hex
        self.root = Path(tempfile.gettempdir()) / ("clarus-bk023-" + run)
        self.root.mkdir()
        (self.root / "owner").write_text(run)
        (self.root / "media").mkdir()
        self.proof = self.root / "manifest.json"
        self.proof.write_text("{}")
        self.m = {
            "profile": "linux-prefork",
            "run": run,
            "root": "/run/bk023",
            "host_root": self.root.as_posix(),
            "code_root": (REPO / "backend").as_posix(),
            "network_name": "bk023-net-" + run,
            "queue": "bk023-" + uuid.uuid4().hex,
            "image_id": image,
            "pg_port": 5432,
            "redis_port": 6379,
            "pg_id": "",
            "redis_id": "",
            "worker_id": "",
        }
        self.name = name
        self.ready = None

    def inspect(self):
        m = self.m
        network = json.loads(docker("network", "inspect", m["network_id"]))[0]
        validate_network(m, network)
        result = {"network": network}
        for kind in ("pg", "redis", "worker"):
            info = json.loads(docker("inspect", m[kind + "_id"]))[0]
            validate_linux_container(m, kind, info)
            result[kind] = info
        return result

    def prepare(self):
        m = self.m
        require(
            not (REPO / "backend/.env").exists(),
            "Linux code mount must not include a host .env",
        )
        labels = [
            "--label",
            "clarus.bk023.owner=" + m["run"],
            "--label",
            "clarus.bk023.disposable=true",
            "--label",
            "clarus.bk023.profile=linux-prefork",
        ]
        m["network_id"] = docker(
            "network", "create", "--internal", *labels, m["network_name"]
        )
        for kind, image, destination, rest in (
            (
                "pg",
                "pgvector/pgvector:pg18",
                "/var/lib/postgresql",
                [
                    "-e",
                    "POSTGRES_USER=bk023",
                    "-e",
                    "POSTGRES_PASSWORD=" + m["run"],
                    "-e",
                    "POSTGRES_DB=bk023",
                ],
            ),
            ("redis", "redis:7.4.11", "/data", []),
        ):
            m[kind + "_id"] = docker(
                "run",
                "-d",
                "--name",
                f"bk023-{kind}-{m['run']}",
                *labels,
                "--network",
                m["network_name"],
                "--tmpfs",
                destination,
                *rest,
                image,
            )
        m["worker_id"] = docker(
            "run",
            "-d",
            "--name",
            "bk023-worker-" + m["run"],
            *labels,
            "--network",
            m["network_name"],
            "--read-only",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--tmpfs",
            "/tmp:rw,nosuid,nodev",
            "--mount",
            f"type=bind,source={m['code_root']},target=/src/backend,readonly",
            "--mount",
            f"type=bind,source={self.root},target=/run/bk023",
            "--mount",
            f"type=bind,source={self.proof},target=/run/bk023/manifest.json,readonly",
            m["image_id"],
            "sleep",
            "infinity",
        )
        (LOCAL / (self.name + "-runtime.json")).write_text(
            json.dumps(m), encoding="utf-8"
        )
        attestation = (
            self.inspect()
        )  # authoritative Docker inspection before service I/O
        wait(
            lambda: (
                subprocess.run(
                    [
                        "docker",
                        "exec",
                        m["pg_id"],
                        "pg_isready",
                        "-h",
                        "127.0.0.1",
                        "-U",
                        "bk023",
                    ],
                    capture_output=True,
                    timeout=20,
                ).returncode
                == 0
            ),
            "PostgreSQL ready",
        )
        for kind in ("pg", "redis"):
            m[kind + "_host"] = attestation[kind]["NetworkSettings"]["Networks"][
                m["network_name"]
            ]["IPAddress"]
        m["pg_system_id"] = docker(
            "exec",
            m["pg_id"],
            "psql",
            "-h",
            "127.0.0.1",
            "-U",
            "bk023",
            "-d",
            "bk023",
            "-Atc",
            "SELECT system_identifier FROM pg_control_system()",
        )
        server = docker("exec", m["redis_id"], "redis-cli", "INFO", "server")
        m["redis_run_id"] = next(
            line.split(":", 1)[1]
            for line in server.splitlines()
            if line.startswith("run_id:")
        )
        require(
            docker(
                "exec",
                m["redis_id"],
                "redis-cli",
                "-n",
                "2",
                "SET",
                "bk023:owner",
                m["run"],
                "NX",
            )
            == "OK",
            "Linux fresh Redis sentinel",
        )
        m["attestation"] = attestation
        # Write in place: the read-only bind keeps this exact inode.
        self.proof.write_text(json.dumps(m), encoding="utf-8")
        self.digest = hashlib.sha256(self.proof.read_bytes()).hexdigest()
        self.driver("setup")

    def execute(self, module, *args, detached=False):
        self.inspect()
        return docker(
            "exec",
            *(["-d"] if detached else []),
            "-e",
            "BK023_LINUX_PROOF=" + self.digest,
            self.m["worker_id"],
            "python",
            "-m",
            module,
            *args,
            timeout=50,
        )

    def driver(self, *args):
        output = self.execute("tests.systemic_linux_driver", *args)
        lines = [line for line in output.splitlines() if line.startswith("{")]
        return json.loads(lines[-1]) if lines else None

    def state_when(self, predicate):
        state = self.driver("status")
        return state if predicate(state) else None

    def start(self):
        old = set(self.root.glob("ready-*.json"))
        self.execute("tests.systemic_linux_worker", detached=True)
        self.ready = wait(
            lambda: next(
                (
                    json_file(p)
                    for p in self.root.glob("ready-*.json")
                    if p not in old and json_file(p)
                ),
                None,
            ),
            "prefork readiness",
        )
        assert self.ready["pool"] == "celery.concurrency.prefork"
        assert self.ready["acks_late"] and self.ready["acks_on_failure_or_timeout"]
        assert not self.ready["reject_on_worker_lost"]
        assert self.ready["visibility_timeout"] == 20
        return self.ready

    def gate(self, name):
        (self.root / ("script-" + self.m["queue"] + ".json")).write_text(
            json.dumps(
                {
                    "id": uuid.uuid4().hex,
                    "rules": [{"kind": "embedding", "actions": [{"gate": name}]}],
                }
            )
        )

    def hit(self, name):
        return wait(lambda: json_file(self.root / (name + ".hit")), "SDK gate " + name)

    def rows(self):
        path = self.root / "worker.log"
        return [
            json.loads(line)
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.startswith("{")
        ]

    def kill(self, hit, group=False):
        self.inspect()  # fresh Docker identity/labels/network/mount check before PID proof/kill
        return self.driver(
            "kill",
            json.dumps(self.ready["identity"]),
            json.dumps(self.ready["identity"] if group else hit["identity"]),
            "group" if group else "child",
        )

    def cleanup(self):
        m = self.m
        # The ownership nonce is also a disposable DB credential. Never expose
        # it through a public evidence filename, even after destroying the DB.
        raw = LOCAL / (
            "s43-"
            + self.name
            + "-"
            + hashlib.sha256(m["run"].encode()).hexdigest()[:12]
        )
        raw.mkdir()
        for pattern in (
            "worker.log",
            "*.hit",
            "ready-*.json",
            "publications.jsonl",
            "provider-*.jsonl",
        ):
            for path in self.root.glob(pattern):
                shutil.copyfile(path, raw / path.name)
        removed = []
        for kind in ("worker", "pg", "redis"):
            if not m.get(kind + "_id"):
                continue
            info = json.loads(docker("inspect", m[kind + "_id"]))[0]
            validate_linux_container(m, kind, info)
            docker("rm", "-f", m[kind + "_id"])
            removed.append(kind)
        if m.get("network_id"):
            network = json.loads(docker("network", "inspect", m["network_id"]))[0]
            validate_network(m, network)
            require(not network.get("Containers"), "Linux network still occupied")
            docker("network", "rm", m["network_id"])
        require(
            self.root.resolve().parent == Path(tempfile.gettempdir()).resolve(),
            "Linux root cleanup containment",
        )
        require(
            (self.root / "owner").read_text() == m["run"]
            and not any(p.is_symlink() for p in self.root.rglob("*")),
            "Linux root cleanup owner/symlinks",
        )
        shutil.rmtree(self.root)
        return {
            "containers_removed": removed,
            "network_removed": True,
            "root_removed": not self.root.exists(),
            "raw_local_only": raw.name,
        }


def run_oracle(name, image, cleanup_control=None):
    experiment = Experiment(name, image)
    result = {"scenario": name, "status": "INCOMPLETE", "visibility_timeout": 20}
    started = time.monotonic()
    try:
        experiment.prepare()
        result["environment_controls"] = experiment.driver("controls")
        experiment.gate("initial")
        ready = experiment.start()
        hit = experiment.hit("initial")
        if cleanup_control:
            try:
                if cleanup_control == "assertion":
                    raise AssertionError(
                        "intentional cleanup control after prefork gate"
                    )
                wait(
                    lambda: False, "intentional external watchdog control", seconds=0.5
                )
            except AssertionError as error:
                assert "intentional cleanup control" in str(
                    error
                ) or "intentional external watchdog control" in str(error)
                result.update(
                    status="PASSED",
                    pool=ready["pool"],
                    control=cleanup_control,
                    child_blocked=True,
                    external_supervisor=True,
                )
                return
        assert hit["identity"]["ppid"] == ready["identity"]["pid"]
        assert hit["attempt"] == 1 and not hit["redelivered"]
        original = experiment.driver("status")
        entry = next(e for e in original["unacked"] if e["id"] == hit["task_id"])
        assert original["document"] == {
            "status": "ready",
            "generation": 0,
            "attempt": 1,
            "text_present": True,
            "chunks": 0,
        }
        assert experiment.driver("foreign-kill-control")[
            "foreign_pid_rejected_before_kill"
        ]
        death = experiment.kill(hit, group=name == "S43B")
        result.update(
            pool=ready["pool"],
            settings=ready,
            initial_message=entry,
            death=death,
            initial_executor=hit,
            reserved_before_kill=True,
        )
        if name == "S43A":
            wait(
                lambda: any(
                    e.get("exception_type") == "WorkerLostError"
                    and e.get("task_id") == hit["task_id"]
                    for e in experiment.rows()
                ),
                "WorkerLostError",
                seconds=35,
            )
            ack = wait(
                lambda: (
                    (s if not s["unacked"] and s["queue_depth"] == 0 else None)
                    if (s := experiment.driver("status"))
                    else None
                ),
                "child-loss acknowledgement",
                seconds=35,
            )
            until = (
                time.monotonic() + 42
            )  # more than two visibility periods, after positive ack proof
            samples = 0
            while time.monotonic() < until:
                state = experiment.driver("status")
                assert not state["unacked"] and state["queue_depth"] == 0
                starts = [
                    e
                    for e in experiment.rows()
                    if e.get("event") == "task.started"
                    and e.get("task_id") == hit["task_id"]
                ]
                assert len(starts) == 1
                samples += 1
            result.update(
                worker_lost_error=True,
                acknowledgement_observed=True,
                redelivery_observed=False,
                absence_window_seconds=42,
                broker_samples=samples,
                state_after_ack=ack["document"],
            )
            experiment.gate("recovery")
            (experiment.root / "recovery.release").touch()
            experiment.driver("recover")
        else:
            after_death = experiment.driver("status")
            assert any(
                e["id"] == entry["id"] and e["body_sha256"] == entry["body_sha256"]
                for e in after_death["unacked"]
            )
            # Start the new consumer after eligibility, avoiding a test-only
            # modification to Kombu's real restore_visible cadence.
            eligible = wait(
                lambda: experiment.state_when(
                    lambda s: s["redis_time"] >= entry["reserved_at"] + 21
                ),
                "Redis visibility eligibility",
                seconds=45,
            )
            experiment.gate("redelivery")
            replacement = experiment.start()
            assert replacement["identity"]["pid"] != ready["identity"]["pid"]
            again = experiment.hit("redelivery")
            assert again["task_id"] == hit["task_id"] and again["redelivered"]
            assert again["attempt"] == 1, (
                "broker redelivery is not an application retry"
            )
            redelivered = experiment.driver("status")
            assert any(
                e["id"] == entry["id"] and e["body_sha256"] == entry["body_sha256"]
                for e in redelivered["unacked"]
            )
            pubs = [
                json.loads(line)
                for line in (experiment.root / "publications.jsonl")
                .read_text()
                .splitlines()
            ]
            index_pubs = [e for e in pubs if e["task"].endswith("index_document")]
            assert len(index_pubs) == 1 and index_pubs[0]["id"] == hit["task_id"]
            (experiment.root / "redelivery.release").touch()
            result.update(
                principal_and_group_killed=True,
                original_unacked_preserved=True,
                eligible_redis_time=eligible["redis_time"],
                redelivery_redis_time=redelivered["redis_time"],
                redelivered_reservation=next(
                    e for e in redelivered["unacked"] if e["id"] == entry["id"]
                ),
                redelivery=again,
                same_body_sha256=True,
                manual_republications=0,
                index_publications=index_pubs,
            )
        final = wait(
            lambda: experiment.state_when(
                lambda s: s["document"]["chunks"] > 0 and not s["unacked"]
            ),
            "final index/ack",
            seconds=45,
        )
        result.update(
            final=final, integrity=experiment.driver("verify"), status="PASSED"
        )
    except BaseException as error:
        result.update(status="FAILED", failure_type=type(error).__name__)
        (LOCAL / (name + "-failure.txt")).write_text(str(error), encoding="utf-8")
        raise
    finally:
        result["seconds"] = round(time.monotonic() - started, 3)
        try:
            result["cleanup"] = experiment.cleanup()
        except BaseException as error:
            result.update(status="FAILED", cleanup_failure_type=type(error).__name__)
            raise
        finally:
            (PUBLIC / (name + ".json")).write_text(
                json.dumps(result, indent=2), encoding="utf-8"
            )
            print(
                json.dumps(
                    {
                        "scenario": name,
                        "status": result["status"],
                        "seconds": result["seconds"],
                    }
                ),
                flush=True,
            )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", choices=["S43A", "S43B"])
    parser.add_argument("--cleanup-control", choices=["assertion", "timeout"])
    parser.add_argument(
        "--prepare",
        action="store_true",
        help="prepare/reuse the owned Linux image only",
    )
    args = parser.parse_args()
    if args.prepare:
        prepare_image()
    build = json_file(LOCAL / "linux-build.json")
    require(build is not None, "Linux preparation missing")
    require(
        (Path(build["root"]) / "owner").read_text() == build["run"],
        "Linux image preparation owner",
    )
    image = json.loads(docker("image", "inspect", build["image"]))[0]
    require(
        image["Config"]["Labels"]["clarus.bk023.owner"] == build["run"],
        "Linux image owner",
    )
    if args.prepare:
        print("Owned Linux image prepared; no experiment executed", flush=True)
        return
    if args.cleanup_control:
        run_oracle("cleanup-" + args.cleanup_control, image["Id"], args.cleanup_control)
    else:
        for name in [args.only] if args.only else ["S43A", "S43B"]:
            run_oracle(name, image["Id"])


if __name__ == "__main__":
    main()
