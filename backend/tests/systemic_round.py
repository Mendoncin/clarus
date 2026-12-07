"""Proposed enforced Linux round boundary for the versioned R5 consumer."""

import hashlib
import hmac
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import types
from contextlib import contextmanager
from pathlib import Path

from .systemic_evidence import source_inventory
from .systemic_support import EnvironmentRejected

_INSTALLATION = None
_CACHE = {}


def _installation(env=None):
    global _INSTALLATION
    if env is not None:
        candidate = Path(env["BK023_PORTABILITY_ROOT"])
        if not candidate.is_absolute() or candidate.resolve() != candidate:
            raise EnvironmentRejected("R5 explicit private installation path")
        if _INSTALLATION is not None and _INSTALLATION != candidate:
            raise EnvironmentRejected("R5 private installation changed")
        _INSTALLATION = candidate
    if _INSTALLATION is None:
        raise EnvironmentRejected("R5 private installation missing")
    return _INSTALLATION


APPROVED_FILES = {
    "durable_v3": "aceb23cf53f6d5e5571fdc5f112fc6d34501ffb3cad88ee8702082248e0cc149",
    "guard": "29c018ac75f8cbacc9bc1139736068c1c37a2a1be8336204ac64075c3c864a9e",
    "durable": "f2e27a066cdb6a810d69c0b67c343d5e305f847ce7e0805d22f277175a9aa6ae",
    "linux": "be407b319b0c2fc731326607b938681fcc47b1f06ac10a2f2918316f2afa3808",
    "pytest_ef02_v2": "815d63890b193c27c74fb06e580b594cff0834ca97dfc4f3bb7b87d0d005c2ac",
}
B2_SELECTORS = {
    "backend/tests/test_systemic_c01.py::test_C01_owned_dump_restore_keeps_authority_current",
    "backend/tests/test_f07_remediation.py::test_A06_A07_D01_D13_independent_processes",
    "backend/tests/test_f07_rv1.py::test_RV1_rollback_and_process_death",
}


def _approved_module(key, env=None):
    private = _installation(env)
    if key == "durable_v3":
        _approved_module("durable")
    elif key in {"durable", "pytest_ef02_v2"}:
        _approved_module("linux")
    elif key == "linux":
        _approved_module("guard")
    package = "_bk023_reviewed_round"
    if package not in sys.modules:
        module = types.ModuleType(package)
        module.__path__ = []
        sys.modules[package] = module
    name = f"{package}.{key}"
    if name not in sys.modules:
        source = private / f"{key}.py"
        owner = source.lstat()
        parent = private.lstat()
        if (
            private.resolve() != private
            or not stat.S_ISDIR(parent.st_mode)
            or parent.st_uid != os.getuid()
            or stat.S_IMODE(parent.st_mode) != 0o700
            or not stat.S_ISREG(owner.st_mode)
            or owner.st_uid != os.getuid()
        ):
            raise EnvironmentRejected("R5 private verifier owner or path")
        data = source.read_bytes()
        if not hmac.compare_digest(
            hashlib.sha256(data).hexdigest(), APPROVED_FILES[key]
        ):
            raise EnvironmentRejected("R5 private verifier digest")
        module = types.ModuleType(name)
        module.__package__ = package
        sys.modules[name] = module
        try:
            exec(compile(data, "bk023-reviewed-guard", "exec"), module.__dict__)
        except BaseException:
            sys.modules.pop(name, None)
            raise
    return sys.modules[name]


def open_ef02_observer(env):
    for name in ("guard", "linux"):
        _approved_module(name, env)
    round_path = Path(env["BK023_PRIVATE_ROUND"])
    return _approved_module("pytest_ef02_v2").open_observer(
        round_path,
        round_path / "evidence/ef02-alerts.jsonl",
    )


def validate_current_round(root, manifest, env, *, claim_id=None, phase="f07"):
    """Bind the consumer to the fresh candidate, daemon, manifests and executor proofs."""
    try:
        guard = _approved_module("guard", env)
        _approved_module("linux")
        durable = _approved_module("durable")
        supplied = Path(env["BK023_PRIVATE_ROUND"])
        rounds = _installation() / "rounds"
        tree = guard.PrivateTree(supplied)
        guard.PrivateTree(rounds)
        guard.need(
            tree.path.parent == rounds and tree.path / "candidate" == root,
            "candidate outside current private round",
        )
        guard.need(
            env.get("TMPDIR") == str(tree.path / "tmp")
            and env.get("DOCKER_CONFIG") == str(tree.path / "docker-config")
            and not env.get("DOCKER_CONTEXT"),
            "round child environment differs",
        )
        candidate = json.loads(tree.read("candidate.json"))
        record = json.loads(tree.read("runtime.json"))
        binding = record["body"]
        daemon = guard.Daemon(**binding["daemon"])
        guard.need(
            env.get("DOCKER_HOST") == daemon.endpoint, "daemon endpoint override"
        )
        guard.need(
            shutil.which("docker", path=env.get("PATH", "")) == "/usr/bin/docker"
            and not any(
                env.get(key)
                for key in ("DOCKER_TLS", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH")
            ),
            "Docker subprocess environment differs",
        )
        lifecycle = _approved_module("durable_v3").Lifecycle(tree)
        _owned_consumer(lifecycle, env)
        if phase == "f07":
            cached = _CACHE.get((os.getpid(), tree.path, _CLEANUP))
            if cached is not None:
                proof, socket_id, cached_manifest = cached
                socket = Path(daemon.endpoint.removeprefix("unix://")).lstat()
                guard.need(
                    (socket.st_dev, socket.st_ino, socket.st_uid) == socket_id
                    and stat.S_ISSOCK(socket.st_mode),
                    "round socket replaced",
                )
                guard.need(
                    cached_manifest == manifest and _stamp(tree, proof.keys()) == proof,
                    "round manifests or attestation files changed",
                )
                # Ordinary preflight still inspects F07 by immutable ID and queries
                # its live cluster through the validated endpoint.
                return
        head = (
            subprocess.check_output(
                ["/usr/bin/git", "-C", str(root), "rev-parse", "HEAD"],
                env={
                    "PATH": "/usr/bin:/bin",
                    "HOME": str(Path.home()),
                    "GIT_OPTIONAL_LOCKS": "0",
                },
                timeout=5,
            )
            .decode()
            .strip()
        )
        inventory = source_inventory(root)
        current_map = guard.sha(guard.canonical(inventory))
        guard.need(
            candidate["head"] == head
            and candidate["source_sha"] == current_map
            and len(inventory) == 534,
            "candidate files or HEAD differ",
        )
        authority = guard.GateAuthority(
            tree,
            tree.read("round-id").decode(),
            candidate["candidate_id"],
            current_map,
            daemon,
            tree.read("gate-key"),
            head=head,
        )
        guard.need(
            hmac.compare_digest(record["mac"], authority.authenticate(binding))
            and all(
                binding.get(key) == value for key, value in authority.binding.items()
            ),
            "round runtime record authentication",
        )
        docker = guard.ReadOnlyDocker(daemon.endpoint, env, tree)
        b1 = guard.Resource(**binding["b1"])
        f07 = guard.Resource(**binding["f07"])
        guard.need(
            b1.kind == f07.kind == "pg"
            and b1.owner != f07.owner
            and b1.container_id != f07.container_id
            and b1.cluster != f07.cluster,
            "round F07 identity must differ from B1",
        )
        b1_sha = binding["b1_sha"]
        guard.need(manifest.get("b1_gate_sha256") == b1_sha, "F07 manifest B1 SHA")

        def probe(resource):
            guard.need(docker.identity() == daemon, "round Docker server changed")
            private, digest = guard.read_manifest(
                tree, tree.path / "tmp", resource.owner
            )
            is_f07 = resource == f07
            profile = "r5-f07" if is_f07 else "pg-only"
            guard.need(
                digest == resource.manifest_sha
                and private.get("profile") == profile
                and private.get("pg_id") == resource.container_id
                and private.get("pg_port") == resource.port
                and private.get("pg_system_id") == resource.cluster,
                "round resource manifest identity",
            )
            if is_f07:
                guard.need(private == manifest, "loaded F07 manifest differs")
            guard.need(
                docker.verified_image("pg") == resource.image_id, "round image differs"
            )
            guard.check_container(resource, docker.resource(resource.container_id))
            output = docker._query(
                "exec",
                "--user",
                "postgres",
                "--env",
                "LC_ALL=C",
                resource.container_id,
                "pg_controldata",
            ).decode()
            identifiers = re.findall(
                r"(?m)^Database system identifier:\s*([0-9]+)\s*$", output
            )
            guard.need(
                identifiers == [resource.cluster], "live PostgreSQL cluster identity"
            )
            guard.check_container(resource, docker.resource(resource.container_id))
            guard.need(
                docker.identity() == daemon,
                "round Docker server changed after inspection",
            )
            return resource

        if phase == "f07":
            authority.validate("B1", b1_sha, b1, probe)
            probe(f07)
            watched = [
                "candidate.json",
                "runtime.json",
                "round-id",
                "gate-key",
                "B1.json",
            ]
            watched.extend(
                entry["path"]
                for entry in json.loads(tree.read("B1.json"))["body"][
                    "artifacts"
                ].values()
            )
            watched.append(f"tmp/clarus-bk023-{f07.owner}/manifest.json")
            if lifecycle.read() is not None:
                watched += ["B2.json", "evidence/r1/summary.json"]
                if _CLEANUP is None:
                    watched += ["environment.json", "evidence/environment-samples.json"]
                watched.extend(
                    entry["path"]
                    for entry in json.loads(tree.read("B2.json"))["body"][
                        "artifacts"
                    ].values()
                )
                watched.extend(
                    "evidence/r1/" + name
                    for name in json.loads(tree.read("evidence/r1/summary.json"))[
                        "artifacts"
                    ]
                )
            _CACHE[(os.getpid(), tree.path, _CLEANUP)] = (
                _stamp(tree, watched),
                (daemon.socket_device, daemon.socket_inode, daemon.socket_uid),
                manifest.copy(),
            )
            return
        guard.need(
            phase in {"claim", "collect", "b3", "admit", "execute", "cleanup"},
            "global round phase",
        )
        b2_sha = guard.sha(tree.read("B2.json"))
        authority.validate("B2", b2_sha, f07, probe, prior=(b1_sha, b1))
        r1_raw = tree.read("evidence/r1/summary.json")
        r1 = json.loads(r1_raw)
        guard.need(
            guard.sha(r1_raw) == binding["r1_summary_sha"]
            and r1["run_id"] == binding["r1_run_id"]
            and r1["head"] == head
            and r1["exit_code"] == 0,
            "current R1 receipt",
        )
        guard.need(
            guard.sha(
                guard.canonical(json.loads(tree.read("evidence/r1/source-sha256.json")))
            )
            == current_map,
            "current R1 source map",
        )
        artifacts = r1["artifacts"]
        guard.need(
            set(artifacts)
            == {
                "source-sha256.json",
                "contracts/pytest-results.json",
                "contracts/pytest.xml",
                "source-contracts/command.xml",
                "javascript/node.xml",
            },
            "mandatory R1 artifacts",
        )
        for name, digest in artifacts.items():
            guard.need(
                guard.sha(tree.read("evidence/r1/" + name)) == digest,
                "R1 artifact digest",
            )
        _validate_r1_artifacts(tree, r1)
        guard.need(
            isinstance(claim_id, str) and re.fullmatch("[a-f0-9]{32}", claim_id),
            "R5 executor claim identity",
        )
        state = lifecycle.read()
        admission_sha = None
        if phase in {"claim", "admit"}:
            env_guard = _approved_module("durable_v3")
            envelope = env_guard.canonical_load(tree, "environment.json")
            document = env_guard.canonical_load(
                tree, "evidence/environment-samples.json"
            )
            admission = env_guard.verify_environment(
                authority,
                envelope,
                document,
                b1_sha=b1_sha,
                b2_sha=b2_sha,
                fresh=phase == "claim",
            )
            admission_sha = guard.sha(guard.canonical(envelope))
            if phase == "admit":
                guard.need(
                    state and state["proof"]["environment_sha"] == admission_sha,
                    "admission differs from claim",
                )
            pg = guard.Resource(**admission["pg"])
            redis = guard.Resource(**admission["redis"])
            guard.need(
                pg in (b1, f07) and redis.kind == "redis",
                "environment service identities",
            )
            probe(pg)
            redis_manifest, redis_sha = guard.read_manifest(
                tree, tree.path / "tmp", redis.owner
            )
            guard.need(
                redis_sha == redis.manifest_sha
                and redis_manifest.get("redis_id") == redis.container_id
                and redis_manifest.get("redis_port") == redis.port
                and redis_manifest.get("redis_run_id") == redis.cluster,
                "environment Redis manifest identity",
            )
            guard.need(
                docker.verified_image("redis") == redis.image_id,
                "environment Redis image identity",
            )
            guard.check_container(redis, docker.resource(redis.container_id))
            info = docker._query(
                "exec", redis.container_id, "redis-cli", "--raw", "INFO", "server"
            ).decode()
            owner = (
                docker._query(
                    "exec",
                    redis.container_id,
                    "redis-cli",
                    "-n",
                    "2",
                    "--raw",
                    "GET",
                    "bk023:owner",
                )
                .decode()
                .strip()
            )
            guard.need(
                re.findall(r"(?m)^run_id:([a-f0-9]+)\r?$", info) == [redis.cluster]
                and owner == redis.owner,
                "environment Redis identity",
            )
            guard.check_container(redis, docker.resource(redis.container_id))
            guard.need(docker.identity() == daemon, "environment daemon changed")
            if phase == "admit":
                _live_environment(root, tree.path.parent)
        gates = {
            "r1_sha": binding["r1_summary_sha"],
            "b1_sha": b1_sha,
            "b2_sha": b2_sha,
        }
        if phase == "claim":
            guard.need(
                binding.get("watchdog_policy") == "systemd-user-reviewed-v3",
                "independent watchdog qualification absent",
            )
            with _approved_module("durable_v3").lock(tree, "f07-consumer"):
                focal = durable.load(tree, "f07-focal.json")
                guard.need(
                    not focal or not focal["active"],
                    "focal lease requires reconciliation",
                )
                lifecycle.claim(
                    claim_id,
                    {**gates, "environment_sha": admission_sha},
                    durable.process_identity(),
                )
        else:
            guard.need(
                state
                and state["claim"] == claim_id
                and all(state["proof"].get(k) == v for k, v in gates.items()),
                "R5 claim mismatch",
            )
            if phase == "collect":
                durable.require_same_process(state["supervisor"], os.getppid())
                lifecycle.transition(
                    claim_id,
                    {"claimed"},
                    "collecting",
                    collector=durable.process_identity(),
                )
            elif phase in {"b3", "admit"}:
                durable.require_same_process(state["supervisor"], os.getpid())
                if phase == "b3":
                    guard.need(state["status"] == "collected", "collection incomplete")
                else:
                    lifecycle.transition(claim_id, {"b3-proven"}, "admitted")
            elif phase == "cleanup":
                guard.need(_CLEANUP == claim_id, "R5 cleanup lease required")
                lifecycle.require_cleanup(claim_id, _quiescent)
            elif phase == "execute":
                cgroup = _executor_in_unit(claim_id)
                files = _CACHE[(os.getpid(), tree.path, _CLEANUP)][0]
                permit = {
                    "files": files,
                    "manifest_sha": guard.sha(guard.canonical(manifest)),
                    "socket": [
                        daemon.socket_device,
                        daemon.socket_inode,
                        daemon.socket_uid,
                    ],
                }
                lifecycle.transition(
                    claim_id,
                    {"launching"},
                    "running",
                    worker_permit=permit,
                    executor={"identity": durable.process_identity(), "cgroup": cgroup},
                )
        return binding["r1_summary_sha"]
    except (
        KeyError,
        OSError,
        RuntimeError,
        TypeError,
        ValueError,
        subprocess.SubprocessError,
    ) as exc:
        raise EnvironmentRejected(
            f"R5 live round check refused ({type(exc).__name__})"
        ) from exc


def _stamp(tree, names):
    result = {}
    for path in names:
        with tree.parent(path) as (fd, name):
            flags = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_CLOEXEC
            try:
                with os.fdopen(os.open(name, flags, dir_fd=fd), "rb") as stream:
                    info = os.fstat(stream.fileno())
                    if (
                        not stat.S_ISREG(info.st_mode)
                        or stat.S_IMODE(info.st_mode) != 0o600
                        or info.st_uid != os.getuid()
                        or info.st_nlink != 1
                    ):
                        raise EnvironmentRejected("R5 cached evidence type changed")
                    # Byte digests catch same-sized writes even when filesystem timestamps coincide.
                    result[path] = (
                        info.st_dev,
                        info.st_ino,
                        hashlib.file_digest(stream, "sha256").hexdigest(),
                    )
            except OSError as exc:
                raise EnvironmentRejected("R5 cached evidence path changed") from exc
    return result


def verify_f07_inspection(manifest, info, env):
    resource = json.loads(_state(env).read("runtime.json"))["body"]["f07"]
    guard = _approved_module("guard", env)
    guard.need(resource["container_id"] == manifest["pg_id"], "F07 live ID differs")
    guard.check_container(guard.Resource(**resource), info)


def _validate_r1_artifacts(tree, summary):
    import xml.etree.ElementTree as ET

    guard = _approved_module("guard")
    counts = {}
    for name in (
        "contracts/pytest.xml",
        "source-contracts/command.xml",
        "javascript/node.xml",
    ):
        cases = list(ET.fromstring(tree.read("evidence/r1/" + name)).iter("testcase"))
        guard.need(
            bool(cases)
            and all(
                not any(
                    case.find(tag) is not None
                    for tag in ("error", "failure", "skipped")
                )
                for case in cases
            ),
            "R1 JUnit outcomes",
        )
        counts[name] = len(cases)
    raw = json.loads(tree.read("evidence/r1/contracts/pytest-results.json"))
    selected = raw["selected"]
    results = raw["results"]
    guard.need(
        raw["executor"] == "pytest"
        and raw["exit_code"] == 0
        and raw["complete"]
        and len(selected)
        == len(set(selected))
        == len(results)
        == counts["contracts/pytest.xml"]
        and {row["nodeid"] for row in results} == set(selected)
        and all(row["status"] == "passed" for row in results),
        "R1 Python result mismatch",
    )
    totals = summary["counts"]
    guard.need(
        totals["passed"] == sum(counts.values())
        and all(
            totals[name] == 0
            for name in ("failed", "errors", "skipped", "not_run", "deselected")
        ),
        "R1 aggregate differs from artifacts",
    )


def _live_environment(root, rounds):
    monitor = _approved_module("linux")
    mem = monitor.key_values(Path("/proc/meminfo"), separator=":")
    if int(mem["MemAvailable"].split()[0]) * 1024 < monitor.MIN_MEMORY:
        raise EnvironmentRejected("R5 current available memory below limit")
    if monitor.own_suite_count([root, rounds], excluded=(os.getpid(),)):
        raise EnvironmentRejected("R5 concurrent suite at admission")


_CLEANUP = None
_RUNNER_PYTEST = False


def _unit(claim):
    if not isinstance(claim, str) or not re.fullmatch("[a-f0-9]{32}", claim):
        raise EnvironmentRejected("R5 claim format")
    return f"bk023-r5-{claim}.service"


def _unit_state(claim):
    output = subprocess.check_output(
        [
            "/usr/bin/systemctl",
            "--user",
            "show",
            _unit(claim),
            "-p",
            "LoadState",
            "-p",
            "ActiveState",
            "-p",
            "MainPID",
            "-p",
            "ControlGroup",
            "-p",
            "RuntimeMaxUSec",
            "-p",
            "KillMode",
            "-p",
            "SendSIGKILL",
            "-p",
            "Restart",
            "-p",
            "UMask",
            "-p",
            "Result",
        ],
        text=True,
        timeout=10,
    )
    return dict(line.split("=", 1) for line in output.splitlines() if "=" in line)


def _cgroup(pid="self"):
    return Path(f"/proc/{pid}/cgroup").read_text().strip().removeprefix("0::")


def _executor_in_unit(claim, *, main_pid=None):
    unit = _unit_state(claim)
    cgroup = _cgroup()
    if not (
        cgroup == unit.get("ControlGroup")
        and cgroup.endswith("/" + _unit(claim))
        and unit.get("MainPID") == str(os.getpid() if main_pid is None else main_pid)
        and unit.get("ActiveState") in {"active", "activating"}
        and unit.get("RuntimeMaxUSec") in {"3h", "10800s"}
        and unit.get("KillMode") == "control-group"
        and unit.get("SendSIGKILL") == "yes"
        and unit.get("Restart") == "no"
        and unit.get("UMask") in {"0077", "077"}
    ):
        raise EnvironmentRejected("R5 independent watchdog unit not verified")
    return cgroup


def _unit_empty(state):
    unit = _unit_state(state["claim"])
    if (
        unit.get("LoadState") not in {"loaded", "not-found"}
        or unit.get("ActiveState") not in {"inactive", "failed"}
        or unit.get("MainPID") != "0"
    ):
        return False
    executor = state.get("executor")
    path = executor["cgroup"] if executor else unit.get("ControlGroup", "")
    if not path:
        return not executor and unit.get("ControlGroup", "") == ""
    root = Path("/sys/fs/cgroup")
    cgroup = root / path.lstrip("/")
    if (
        cgroup.name != _unit(state["claim"])
        or cgroup.resolve() != cgroup
        or not cgroup.is_relative_to(root)
    ):
        return False
    try:
        return "populated 0" in (cgroup / "cgroup.events").read_text().splitlines()
    except FileNotFoundError:
        return not cgroup.exists()


def _quiescent(state):
    durable = _approved_module("durable_v3")
    collector = state.get("collector")
    if collector and not durable.ended(collector):
        return False
    executor = state.get("executor")
    if executor is None:
        return (
            state["status"] == "failed-setup"
            and state.get("no_executor") is True
            and _unit_empty(state)
        )
    return durable.ended(executor["identity"]) and _unit_empty(state)


def _state(env):
    guard = _approved_module("guard", env)
    path = Path(env["BK023_PRIVATE_ROUND"])
    if path.parent != _installation(env) / "rounds":
        raise EnvironmentRejected("R5 private round path")
    return guard.PrivateTree(path)


def _owned_consumer(lifecycle, env):
    state = lifecycle.read()
    if _CLEANUP is not None:
        if (
            not state
            or _CLEANUP != state["claim"]
            or state["status"] not in {"finished", "failed-setup"}
        ):
            raise EnvironmentRejected("R5 cleanup claim mismatch")
        return
    if state is None:
        if env.get("BK023_R5_CLAIM") or env.get("BK023_R5_ROLE"):
            raise EnvironmentRejected("R5 claim missing")
        return
    durable = _approved_module("durable_v3")
    role = env.get("BK023_R5_ROLE")
    if role is None and durable.process_identity() == state["supervisor"]:
        if state["status"] in {"claimed", "collected", "b3-proven", "admitted"}:
            return
    if env.get("BK023_R5_CLAIM") != state["claim"]:
        raise EnvironmentRejected("F07 reserved for global owner")
    base = _approved_module("durable")
    if role == "collect" and state["status"] in {"claimed", "collecting", "collected"}:
        base.require_same_process(state["supervisor"], os.getppid())
    elif role == "execute" and state["status"] == "launching":
        _executor_in_unit(state["claim"])
    elif role == "execute" and state["status"] == "running":
        executor = state["executor"]
        if _cgroup() != executor["cgroup"]:
            raise EnvironmentRejected("F07 executor group differs")
        base.require_same_process(executor["identity"], executor["identity"]["pid"])
    else:
        raise EnvironmentRejected("F07 consumer outside its lifecycle")


@contextmanager
def cleanup_lease(env, claim):
    global _CLEANUP
    durable = _approved_module("durable_v3", env)
    tree = _state(env)
    _unit(claim)
    with durable.lock(tree, "r5-lifecycle"):
        durable.Lifecycle(tree).require_cleanup(claim, _quiescent)
        _CLEANUP = claim
        try:
            yield
        finally:
            _CLEANUP = None


def cleanup_docker(manifest, env):
    durable = _approved_module("durable_v3", env)
    tree = _state(env)
    durable.Lifecycle(tree).require_cleanup(_CLEANUP, _quiescent)
    guard = _approved_module("guard")
    binding = json.loads(tree.read("runtime.json"))["body"]
    daemon = guard.Daemon(**binding["daemon"])
    docker = guard.ReadOnlyDocker(daemon.endpoint, env, tree)
    guard.need(docker.identity() == daemon, "cleanup Docker daemon")
    info = docker.resource(manifest["pg_id"])
    verify_f07_inspection(manifest, info, env)
    durable.require_no_exec(info)


@contextmanager
def f07_focal_lease(env):
    base = _approved_module("durable_v3", env)
    tree = _state(env)
    with base.lock(tree, "f07-consumer"):
        lifecycle = base.Lifecycle(tree)
        prior = base.load(tree, "f07-focal.json")
        if lifecycle.read() is not None or (prior is not None and prior["active"]):
            raise EnvironmentRejected("global claim or unresolved focal lease")
        identity = base.process_identity()
        base.store(tree, "f07-focal.json", {"active": True, "owner": identity})
        try:
            yield
        finally:
            base.store(tree, "f07-focal.json", {"active": False, "owner": identity})


def worker_entry(root, manifest, env):
    """Fast transfer only to a direct worker of the admitted live executor."""
    tree = _state(env)
    base = _approved_module("durable")
    gate = _approved_module("durable_v3")
    guard = _approved_module("guard")
    state = gate.Lifecycle(tree).read()
    _owned_consumer(gate.Lifecycle(tree), env)
    if state is None:
        focal = base.load(tree, "f07-focal.json")
        guard.need(focal and focal["active"], "F07 worker missing focal lease")
        base.require_same_process(focal["owner"], os.getppid())
        return
    executor = state["executor"]
    guard.need(
        os.getppid() == executor["identity"]["pid"] and _cgroup() == executor["cgroup"],
        "orphan or foreign F07 worker",
    )
    guard.need(tree.path / "candidate" == root, "F07 worker candidate")
    permit = state["worker_permit"]
    proof = _stamp(tree, permit["files"])
    guard.need(
        {name: list(value) for name, value in proof.items()} == permit["files"]
        and guard.sha(guard.canonical(manifest)) == permit["manifest_sha"],
        "F07 worker permit integrity",
    )
    _CACHE[(os.getpid(), tree.path, None)] = (
        proof,
        tuple(permit["socket"]),
        manifest.copy(),
    )


@contextmanager
def mark_pytest_runner():
    global _RUNNER_PYTEST
    previous = _RUNNER_PYTEST
    _RUNNER_PYTEST = True
    try:
        yield
    finally:
        _RUNNER_PYTEST = previous


def guard_direct_pytest(env):
    """Allow F07 pytest in the marked runner or under the live R5 executor."""
    if not env.get("BK023_MANIFEST") or _RUNNER_PYTEST:
        return
    manifest = json.loads(Path(env["BK023_MANIFEST"]).read_bytes())
    if manifest.get("profile") != "r5-f07":
        return
    if env.get("BK023_R5_ROLE") != "execute":
        raise EnvironmentRejected("F07 direct pytest lacks an authorized runner")
    try:
        tree = _state(env)
        guard = _approved_module("guard")
        base = _approved_module("durable")
        state = _approved_module("durable_v3").Lifecycle(tree).read()
        claim = env.get("BK023_R5_CLAIM")
        guard.need(
            state
            and state["claim"] == claim
            and state["status"] == "running"
            and state["unit"] == _unit(claim),
            "R5 nested pytest claim or phase",
        )
        executor = state["executor"]
        identity = executor["identity"]
        pid = identity["pid"]
        guard.need(
            _executor_in_unit(claim, main_pid=pid) == executor["cgroup"]
            and _cgroup(pid) == executor["cgroup"],
            "R5 nested pytest group differs",
        )
        guard.need(
            guard.sha(guard.canonical(manifest))
            == state["worker_permit"]["manifest_sha"],
            "R5 nested pytest manifest differs",
        )
        child = base.process_identity()
        while child["parent"] > 1:
            parent = base.process_identity(child["parent"])
            guard.need(
                parent["uid"] == os.getuid()
                and parent["start_ticks"] <= child["start_ticks"],
                "R5 nested pytest ancestry changed",
            )
            if parent["pid"] == pid:
                guard.need(
                    parent == identity, "R5 nested pytest executor identity changed"
                )
                return
            child = parent
        raise EnvironmentRejected("F07 direct pytest is outside the executor ancestry")
    except (
        KeyError,
        OSError,
        TypeError,
        ValueError,
        IndexError,
        subprocess.SubprocessError,
    ) as exc:
        raise EnvironmentRejected(f"R5 nested pytest refused ({exc})") from exc


def write_database_intent(manifest, env, claim, payload):
    tree = _state(env)
    name = Path(manifest["root"]).relative_to(tree.path).as_posix()
    base = _approved_module("durable_v3")
    intent = {**payload, "claim": claim}
    relative = name + "/r5-execution-intent.json"
    base.store(tree, relative, intent)
    digest = hashlib.sha256(tree.read(relative)).hexdigest()
    base.Lifecycle(tree).transition(
        claim, {"collected"}, "b3-proven", intent_sha=digest
    )


def read_database_intent(manifest, env):
    tree = _state(env)
    name = Path(manifest["root"]).relative_to(tree.path).as_posix()
    state = _approved_module("durable_v3").Lifecycle(tree).read()
    raw = tree.read(name + "/r5-execution-intent.json")
    if (
        not state
        or state["claim"] != _CLEANUP
        or state.get("intent_sha") != hashlib.sha256(raw).hexdigest()
    ):
        raise EnvironmentRejected("R5 cleanup intent differs from durable B3 proof")
    return json.loads(raw)


def controlled_environment(env):
    durable = _approved_module("durable_v3", env)
    return {
        **durable.child_environment(env),
        "LC_ALL": "C.UTF-8",
        "LANG": "C.UTF-8",
        "PYTHONUTF8": "1",
        "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
    }


def install_supervisor_handlers():
    previous = {}

    def interrupted(signum, frame):
        raise InterruptedError(f"R5 supervisor signal {signum}")

    for signum in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        previous[signum] = signal.signal(signum, interrupted)
    return previous


def restore_supervisor_handlers(previous):
    for signum, handler in previous.items():
        signal.signal(signum, handler)


def finish_collection(env, claim, code):
    base = _approved_module("durable", env)
    lifecycle = _approved_module("durable_v3").Lifecycle(_state(env))
    state = lifecycle.read()
    base.require_same_process(state["supervisor"], os.getpid())
    if code == 0:
        lifecycle.transition(claim, {"collecting"}, "collected")
    elif state["status"] in {"claimed", "collecting"}:
        lifecycle.transition(
            claim,
            {state["status"]},
            "failed-setup",
            no_executor=True,
            outcome={"kind": "collection", "exit": code},
        )


def finish_supervisor(env, claim, code):
    base = _approved_module("durable", env)
    lifecycle = _approved_module("durable_v3").Lifecycle(_state(env))
    state = lifecycle.read()
    if not state:
        raise EnvironmentRejected("R5 claim was not created")
    base.require_same_process(state["supervisor"], os.getpid())
    if state["status"] not in {"finished", "uncertain", "failed-setup"}:
        uncertain = state["status"] in {"collecting", "launching", "running"}
        lifecycle.transition(
            claim,
            {state["status"]},
            "uncertain" if uncertain else "failed-setup",
            no_executor=not uncertain,
            outcome={"kind": "setup_or_collection", "exit": code},
        )


def supervised_run(command, *, cwd, env, stdout, timeout):
    base = _approved_module("durable", env)
    lifecycle = _approved_module("durable_v3").Lifecycle(_state(env))
    claim = env["BK023_R5_CLAIM"]
    state = lifecycle.read()
    base.require_same_process(state["supervisor"], os.getpid())
    if timeout != 10800:
        raise EnvironmentRejected("R5 watchdog limit differs")
    lifecycle.transition(claim, {"admitted"}, "launching", unit=_unit(claim))
    child_env = controlled_environment(env)
    argv = [
        "/usr/bin/systemd-run",
        "--user",
        "--quiet",
        "--wait",
        "--pipe",
        "--service-type=exec",
        f"--unit={_unit(claim)}",
        "--property=RuntimeMaxSec=10800",
        "--property=TimeoutStopSec=10",
        "--property=KillMode=control-group",
        "--property=SendSIGKILL=yes",
        "--property=Restart=no",
        "--property=UMask=0077",
        f"--working-directory={cwd}",
        "/usr/bin/env",
        "-i",
        *(f"{k}={v}" for k, v in sorted(child_env.items())),
        *command,
    ]
    try:
        with subprocess.Popen(
            argv,
            env=child_env,
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            stdout=stdout,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        ) as launcher:
            try:
                code = launcher.wait(timeout=timeout + 60)
            except BaseException:
                try:
                    subprocess.run(
                        ["/usr/bin/systemctl", "--user", "stop", _unit(claim)],
                        timeout=25,
                        check=False,
                        stdin=subprocess.DEVNULL,
                    )
                finally:
                    if launcher.poll() is None:
                        launcher.kill()
                raise
        state = lifecycle.read()
        if state["status"] == "launching" and _unit_empty(state):
            lifecycle.transition(
                claim,
                {"launching"},
                "failed-setup",
                no_executor=True,
                outcome={"kind": "systemd_setup", "exit": code or 3},
            )
            return code or 3, {
                "unit": _unit(claim),
                "timeout_seconds": timeout,
                "setup_failed": True,
                "timed_out": False,
            }
        if not _quiescent(state):
            raise EnvironmentRejected("R5 executor exit/quiescence unproved")
        result = _unit_state(claim).get("Result")
        timed_out = result == "timeout"
        code = 124 if timed_out else code
        lifecycle.transition(
            claim,
            {"running"},
            "finished",
            outcome={"kind": "service_exit", "exit": code, "systemd_result": result},
        )
        return code, {
            "unit": _unit(claim),
            "timeout_seconds": timeout,
            "timed_out": timed_out,
            "group_quiescent": True,
        }
    except BaseException as error:
        lifecycle.transition(
            claim,
            {"launching", "running"},
            "uncertain",
            outcome={"kind": type(error).__name__, "exit": 3},
        )
        raise


def observer_exit(observer, test_exit):
    if observer is not None and observer.failure:
        print(f"ENV: EF02 observer failed ({observer.failure})", file=sys.stderr)
        return 3
    return test_exit
