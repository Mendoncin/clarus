"""Operate the rootless, local-only Compose demonstration."""

import argparse
import fcntl
import hashlib
import hmac
import http.client
import json
import os
import pwd
import re
import secrets
import socket
import stat
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

import demo_backup
import demo_release
from demo_identity import (
    MISMATCH,
    STATE,
    STEPS,
    StateMismatch,
    atomic_json,
    atomic_write,
    matches_volume_generation,
    read_journal,
    sync_directory,
    volume_generation,
)
from volume_guard import GuardError, VolumeGuard

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "compose.demo.yaml"
# The reviewed transition adds only volume-nocopy to the existing mounts.
NOCOPY_CONFIGS = {
    "0f99a7eb03e6b8c0cda9d970cff6027141b7c4909249c5636e112a554a1081a5",
    "c14513539b5bb64e6b9729c96d410c2bea804fddf113d92bd0bc2543e1667867",
}
MAIN = "clarus-demo"
VOLUMES = ("postgres", "broker", "cache", "media", "state")
NETWORKS = ("default", "browser")
SERVICES = (
    "postgres",
    "broker",
    "cache",
    "api",
    "worker",
    "reconciler",
    "host-page",
    "ingress",
)
ONESHOTS = ("migrate", "grants", "state-owner", "bootstrap", "verify")
LABEL = "com.docker.compose."
POSTGRES_IMAGE = "pgvector/pgvector:pg18@sha256:2358fcba361ed2233a5ed81b5fe4ca779ccb304120ce531a3bf51c0ed7e2bc11"
LOCAL_FILES = ("demo.env", "credentials.txt", "identity.json")
ACCOUNT_NAMES = {
    "OPERATOR": ("operador@demo.example", "Django Admin"),
    "UNIVERSIDADE_ADMIN": ("admin@universidade.example", "Universidade, administração"),
    "UNIVERSIDADE_MEMBER": ("member@universidade.example", "Universidade, membro"),
    "EMPRESA_ADMIN": ("admin@empresa.example", "Empresa, administração"),
    "EMPRESA_MEMBER": ("member@empresa.example", "Empresa, membro"),
}
KEYS = {
    f"DEMO_{item}"
    for item in (
        "SECRET_KEY",
        "DB_ADMIN_PASSWORD",
        "OWNER_PASSWORD",
        "APP_PASSWORD",
        "BROKER_PASSWORD",
        "CACHE_PASSWORD",
    )
} | {f"DEMO_{item}_PASSWORD" for item in ACCOUNT_NAMES}


class Failure(Exception):
    pass


def require(condition, message):
    if not condition:
        raise Failure(message)


def mismatch(condition):
    if not condition:
        raise StateMismatch(MISMATCH)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def safe_path(path):
    require(path == path.resolve(), f"Symlink ou caminho não canônico recusado: {path}")


def local_file(path):
    safe_path(path)
    info = path.lstat()
    require(
        stat.S_ISREG(info.st_mode)
        and info.st_uid == os.getuid()
        and info.st_nlink == 1
        and not info.st_mode & 0o077,
        f"Arquivo de estado inseguro: {path.name}",
    )


class Demo:
    root = ROOT
    check_local_file = staticmethod(local_file)

    def __init__(self, args):
        self.disposable = bool(args.instance)
        self.project = f"{MAIN}-test-{args.instance}" if self.disposable else MAIN
        user_home = pwd.getpwuid(os.getuid()).pw_dir
        base = Path(user_home) / ".local/state"
        self.home = (
            base / "clarus-demo-instances" / args.instance
            if self.disposable
            else base / MAIN
        )
        configured = os.environ.get("CLARUS_DEMO_HOME")
        require(
            not configured or configured == str(self.home),
            "Diretório de estado fora do caminho autorizado.",
        )
        self.ports = tuple(args.ports or (18080, 18081))
        if self.disposable:
            require(
                args.ports
                and len(set(self.ports)) == 2
                and all(
                    1024 <= p <= 65535 and p not in (18080, 18081) for p in self.ports
                ),
                "A instância descartável exige duas portas próprias.",
            )
        else:
            require(not args.ports, "As portas da demo principal são fixas.")
        self.environment = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith(("COMPOSE_", "DEMO_", "DOCKER_"))
        }
        self.environment.update(
            HOME=user_home,
            COMPOSE_DISABLE_ENV_FILE="1",
            DEMO_IMAGE="clarus:" + (self.project if self.disposable else "demo"),
            DEMO_API_PORT=str(self.ports[0]),
            DEMO_HOST_PAGE_PORT=str(self.ports[1]),
        )
        require(
            not os.environ.get("DOCKER_HOST")
            and os.environ.get("DOCKER_CONTEXT", "rootless") == "rootless",
            "Contexto Docker incorreto. Use DOCKER_CONTEXT=rootless sem DOCKER_HOST.",
        )
        self.lock_fd = None
        self.config = CONFIG
        self.project_directory = ROOT
        self.origin_config = CONFIG
        self.release_base = base / "clarus-demo-releases" / self.project
        self.legacy = False
        self.upgrade_requested = getattr(args, "upgrade", False)
        self.release = None
        self.identity = None
        self.values = {}
        self.compose_model = {}
        self.lock_path = base / "clarus-demo-locks" / self.project
        self.password_path = self.home / "demo.env"
        self.marker = self.home / "identity.json"
        self.plan = self.home / "reset.json"
        self.restore_plan = self.home / "restore.json"
        self.backup_directory = getattr(args, "backup_directory", None)
        self.reuse = self.home / "reuse.json"
        self.guard_record = self.home / "guard.json"
        self.guard_id = None

    def run(self, command, label, *, input=None, timeout=60, report=False):
        try:
            result = subprocess.run(
                command,
                env=self.environment,
                cwd=ROOT,
                text=True,
                input=input,
                capture_output=True,
                timeout=timeout,
                pass_fds=() if self.lock_fd is None else (self.lock_fd,),
            )
        except (OSError, subprocess.TimeoutExpired):
            raise Failure(f"{label}: indisponível ou tempo esgotado.") from None
        if result.returncode:
            if MISMATCH in result.stderr:
                raise StateMismatch(MISMATCH)
            if label == "bootstrap" and "sessão PostgreSQL" in result.stderr:
                raise Failure("Bootstrap interrompido: sessão PostgreSQL indisponível.")
            if report and label == "verify":
                print(result.stdout, end="", flush=True)
            raise Failure(f"{label}: falhou (código {result.returncode}).")
        if report:
            print(result.stdout, end="", flush=True)
        return result.stdout.strip()

    def docker(self, *args, label="Docker", **kwargs):
        return self.run(["docker", "--context", "rootless", *args], label, **kwargs)

    def compose(self, *args, label=None, env_file=None, **kwargs):
        if self.release:
            demo_release.verify(self.release_base, self.release)
        return self.docker(
            "compose",
            "--env-file",
            str(env_file or self.password_path),
            "-p",
            self.project,
            "-f",
            str(self.config),
            "--project-directory",
            str(self.project_directory),
            *args,
            label=label or args[0],
            **kwargs,
        )

    def preflight(self):
        expected = f"unix:///run/user/{os.getuid()}/docker.sock"
        endpoint = self.docker(
            "context", "inspect", "rootless", "--format", "{{.Endpoints.docker.Host}}"
        )
        require(
            endpoint == expected and stat.S_ISSOCK(Path(expected[7:]).stat().st_mode),
            "Endpoint rootless local incorreto.",
        )
        info = json.loads(self.docker("info", "--format", "{{json .}}"))
        require(
            "name=rootless" in (info.get("SecurityOptions") or []),
            "Docker rootless obrigatório.",
        )
        self.docker_root = Path(info["DockerRootDir"])
        self.docker("compose", "version", label="Docker Compose")
        safe_path(self.home)
        if self.home.exists():
            info = self.home.stat()
            require(
                stat.S_ISDIR(info.st_mode)
                and info.st_uid == os.getuid()
                and stat.S_IMODE(info.st_mode) == 0o700,
                "Diretório de estado deve pertencer ao usuário e ter modo 0700.",
            )

    def load_local(self, *, resetting=False):
        if self.marker.exists():
            local_file(self.marker)
            self.identity = json.loads(self.marker.read_text())
            require(
                self.identity.get("version") == 1
                and self.identity.get("project") == self.project
                and self.identity.get("root") == str(ROOT)
                and self.identity.get("home") == str(self.home)
                and self.identity.get("ports") == list(self.ports)
                and re.fullmatch("[0-9a-f]{32}", self.identity.get("installation", "")),
                "Marcador de identidade inválido para este alvo.",
            )
            self.environment["DEMO_INSTALLATION_ID"] = self.identity["installation"]
        if self.identity and self.identity.get("release"):
            self.select_release(self.identity["release"])
            self.require_config(self.identity["config"])
        elif self.identity and self.identity["phase"] == "bound":
            self.select_legacy()
        elif resetting and self.plan.exists():
            local_file(self.plan)
            plan = json.loads(self.plan.read_text())
            if plan.get("release"):
                self.select_release(plan["release"])
        for name in LOCAL_FILES:
            path = self.home / name
            if path.is_symlink() or path.exists():
                local_file(path)
        if resetting or not self.password_path.is_file():
            return
        lines = self.password_path.read_text().splitlines()
        try:
            self.values = dict(line.split("=", 1) for line in lines)
        except ValueError:
            raise StateMismatch(MISMATCH) from None
        mismatch(
            len(lines) == len(KEYS)
            and set(self.values) == KEYS
            and all(
                re.fullmatch("[0-9a-f]{20}|[0-9a-f]{64}", v)
                for v in self.values.values()
            )
        )
        self.refresh_model()

    def refresh_model(self):
        self.compose_model = json.loads(
            self.compose(
                "--profile",
                "ops",
                "config",
                "--format",
                "json",
                label="Configuração Compose",
            )
        )

    def save_identity(self):
        atomic_json(self.marker, self.identity)

    def new_identity(self, *, legacy=False, volumes=None, birth=None):
        self.home.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.identity = dict(
            version=1,
            project=self.project,
            root=str(ROOT),
            home=str(self.home),
            ports=list(self.ports),
            installation=secrets.token_hex(16),
            phase="adopting" if legacy else "new",
        )
        if volumes is not None:
            self.identity["volume"] = volumes
        if birth is not None:
            self.identity["volume_birth"] = birth
        self.save_identity()
        self.environment["DEMO_INSTALLATION_ID"] = self.identity["installation"]

    def generate(self):
        if not self.password_path.exists():
            account_keys = {f"DEMO_{account}_PASSWORD" for account in ACCOUNT_NAMES}
            lines = [
                f"{key}={secrets.token_hex(10 if key in account_keys else 32)}"
                for key in sorted(KEYS)
            ]
            atomic_write(self.password_path, "\n".join(lines) + "\n")
        self.load_local()
        path = self.home / "credentials.txt"
        if not path.exists():
            table = [
                f"{role}\n  e-mail: {email}\n  senha:  {self.values[f'DEMO_{name}_PASSWORD']}\n"
                for name, (email, role) in ACCOUNT_NAMES.items()
            ]
            atomic_write(
                path,
                "Senhas iniciais da demonstração local do Clarus.\n\n"
                + "\n".join(table),
            )

    def credentials(self):
        mismatch(bool(self.values) and (self.home / "credentials.txt").is_file())
        fingerprints = {n: digest(self.home / n) for n in LOCAL_FILES[:2]}
        if self.identity and "credentials" in self.identity:
            mismatch(self.identity["credentials"] == fingerprints)
        return fingerprints

    def inventory(self):
        """Collect only fixed Compose resources and reject every foreign attachment."""
        if self.release:
            demo_release.verify(self.release_base, self.release)
        containers = self.inspect("container", "ps", "-aq", "--no-trunc")
        volumes = self.inspect("volume", "volume", "ls", "-q")
        networks = self.inspect("network", "network", "ls", "-q", "--no-trunc")
        result = {"volume": {}, "network": {}, "container": {}}
        self.running = {}
        self.active_containers = False
        self.stale_network_containers = set()
        self.volume_paths = {}

        def own(entry):
            return entry.get(LABEL + "project") == self.project

        for kind, items, keys in (
            ("volume", volumes, VOLUMES),
            ("network", networks, NETWORKS),
        ):
            names = {f"{self.project}_{key}": key for key in keys}
            for row in items:
                name = row["Name"]
                labels = row.get("Labels") or {}
                if name not in names and not own(labels):
                    continue
                require(
                    name in names
                    and name not in result[kind]
                    and own(labels)
                    and labels.get(LABEL + kind) == names[name],
                    f"Identidade Docker divergente: {kind} {name}.",
                )
                key = names[name]
                if kind == "volume":
                    path = self.docker_root / "volumes" / name / "_data"
                    safe_path(path)
                    require(
                        row["Driver"] == "local"
                        and row["Scope"] == "local"
                        and not row.get("Options")
                        and row["Mountpoint"] == str(path)
                        and path.is_dir(),
                        f"Volume fora do escopo: {name}.",
                    )
                    self.volume_paths[key] = path
                    proof = [row["CreatedAt"], path.stat().st_ino]
                else:
                    expected = (
                        {"com.docker.network.bridge.gateway_mode_ipv4": "isolated"}
                        if key == "default"
                        else {}
                    )
                    require(
                        row["Driver"] == "bridge"
                        and row["Scope"] == "local"
                        and row["Internal"] == (key == "default")
                        and row.get("EnableIPv4", True)
                        and not row["EnableIPv6"]
                        and not any(
                            row.get(flag)
                            for flag in ("Attachable", "Ingress", "ConfigOnly")
                        )
                        and row["IPAM"]["Driver"] == "default"
                        and not row["IPAM"].get("Options")
                        and (row["Options"] or {}) == expected,
                        f"Rede fora do escopo: {name}.",
                    )
                    proof = [row["Id"]]
                result[kind][name] = [*proof, labels]

        network_ids = {proof[0] for proof in result["network"].values()}
        live_network_ids = {row["Id"] for row in networks}
        network_names = {f"{self.project}_{key}" for key in NETWORKS}
        protected = [self.home, *self.volume_paths.values()]
        if self.release:
            protected.append(self.release_base)
        for row in containers:
            if row["Id"] == self.guard_id:
                continue
            labels = row["Config"]["Labels"] or {}
            name = row["Name"].lstrip("/")
            service = labels.get(LABEL + "service")
            attached = {m["Name"] for m in row["Mounts"] if m["Type"] == "volume"}
            joined = row["NetworkSettings"]["Networks"] or {}
            shares = attached & result["volume"].keys() or any(
                n in result["network"] or ep["NetworkID"] in network_ids
                for n, ep in joined.items()
            )
            if not own(labels):
                binds = [
                    Path(m["Source"]).resolve()
                    for m in row["Mounts"]
                    if m["Type"] == "bind"
                ]
                shares = shares or any(
                    source == path or source in path.parents or path in source.parents
                    for source in binds
                    for path in protected
                )
                require(
                    not shares, f"Recurso da demo conectado a outro contêiner: {name}."
                )
                require(
                    name
                    not in {f"{self.project}-{s}-1" for s in (*SERVICES, *ONESHOTS)},
                    f"Nome reservado ocupado por outro projeto: {name}.",
                )
                continue
            require(
                labels.get(LABEL + "project.config_files") == str(self.origin_config)
                and labels.get(LABEL + "project.working_dir")
                == str(self.project_directory)
                and labels.get(LABEL + "project.environment_file")
                == str(self.password_path)
                and service in (*SERVICES, *ONESHOTS),
                f"Origem Compose divergente: {name}.",
            )
            require(
                attached <= result["volume"].keys() and set(joined) <= network_names,
                f"Contêiner conectado a recursos externos: {name}.",
            )
            for network, endpoint in joined.items():
                current_id = result["network"].get(network, [None])[0]
                endpoint_id = endpoint["NetworkID"]
                if current_id and (current_id == endpoint_id or not endpoint_id):
                    continue
                require(
                    not row["State"]["Running"] and endpoint_id not in live_network_ids,
                    f"Rede divergente para {name}: {network}.",
                )
                self.stale_network_containers.add(name)
            require(
                row["HostConfig"]["NetworkMode"]
                in ("none", f"{self.project}_default", f"{self.project}_browser"),
                f"Namespace de rede inesperado: {name}.",
            )
            self.active_containers |= (
                row["State"]["Running"] or row["State"]["Restarting"]
            )
            if self.compose_model:
                self.check_container(row, service, name)
            if self.release and service not in (
                "postgres",
                "broker",
                "cache",
                "grants",
            ):
                require(
                    row["Image"] == self.release["image"], f"Imagem divergente: {name}."
                )
            if service in SERVICES:
                require(
                    service not in self.running
                    and name == f"{self.project}-{service}-1",
                    f"Serviço duplicado ou nome fora do escopo: {name}.",
                )
                self.running[service] = row
            result["container"][name] = [row["Id"], service, labels]
        for row in networks:
            if row["Name"] in result["network"]:
                require(
                    set(row.get("Containers") or {})
                    <= {p[0] for p in result["container"].values()},
                    f"Rede compartilhada: {row['Name']}.",
                )
        return result

    def inspect(self, kind, *listing):
        # One-shot containers from independent projects can disappear between
        # listing and inspection. A fresh full snapshot still fails closed.
        for attempt in range(6):
            identifiers = self.docker(*listing).splitlines()
            if not identifiers:
                return []
            try:
                return json.loads(
                    self.docker(
                        kind,
                        "inspect",
                        *identifiers,
                        label=f"Inventário Docker ({kind})",
                    )
                )
            except Failure:
                if attempt == 5:
                    raise
                time.sleep(0.15 * (attempt + 1))

    def check_container(self, row, service, name):
        definition = self.compose_model["services"][service]
        expected = {}
        for mount in definition.get("volumes", []):
            source = mount["source"]
            if mount["type"] == "volume":
                source = f"{self.project}_{source}"
            expected[mount["target"]] = (
                mount["type"],
                source,
                not mount.get("read_only", False),
            )
        actual = {
            m["Destination"]: (m["Type"], m.get("Name", m["Source"]), m["RW"])
            for m in row["Mounts"]
        }
        require(actual == expected, f"Montagens inesperadas: {name}.")
        require(
            all(
                m["Driver"] == "local"
                and m["Source"]
                == str(self.docker_root / "volumes" / m["Name"] / "_data")
                for m in row["Mounts"]
                if m["Type"] == "volume"
            ),
            f"Origem do volume montado diverge: {name}.",
        )
        networks = row["NetworkSettings"]["Networks"] or {}
        network_names = {
            f"{self.project}_{key}" for key in definition.get("networks", {})
        }
        require(
            set(networks) <= network_names
            and (not row["State"]["Running"] or set(networks) == network_names),
            f"Topologia do contêiner divergente: {name}.",
        )
        bindings = (
            {
                "8080/tcp": [{"HostIp": "127.0.0.1", "HostPort": str(self.ports[0])}],
                "8081/tcp": [{"HostIp": "127.0.0.1", "HostPort": str(self.ports[1])}],
            }
            if service == "ingress"
            else {}
        )
        require(
            (row["HostConfig"]["PortBindings"] or {}) == bindings,
            f"Portas inesperadas: {name}.",
        )

    def base_matches(self, inventory):
        require(
            inventory["volume"] == self.identity["volume"],
            "DEMO_VOLUME_MISMATCH: volumes ausentes ou substituídos. "
            "Use restore com um backup autenticado da instalação.",
        )
        if "volume_birth" in self.identity:
            require(
                matches_volume_generation(
                    self.identity["volume_birth"],
                    self.volume_birth(inventory["volume"]),
                ),
                "DEMO_VOLUME_MISMATCH: geração física dos volumes divergente.",
            )

    def image_id(self):
        image = self.docker(
            "image",
            "inspect",
            "--format",
            "{{.Id}}",
            self.environment["DEMO_IMAGE"],
            label="Imagem local da demonstração",
        )
        if self.release:
            require(
                image == self.release["image"], "Digest da imagem vinculada diverge."
            )
        return image

    def volume_markers(self):
        return {
            key: hmac.digest(
                self.values["DEMO_SECRET_KEY"].encode(),
                f"clarus-volume:{self.project}:{self.identity['installation']}:{key}".encode(),
                "sha256",
            ).hex()
            for key in VOLUMES
        }

    @contextmanager
    def temporary_guard(self, volumes, *, writable):
        record = {
            "project": self.project,
            "image": self.image_id(),
            "token": secrets.token_hex(12),
            "volumes": volumes,
            "writable": writable,
        }
        atomic_json(self.guard_record, record)
        guard = VolumeGuard(
            self, record["token"], record["image"], volumes, writable=writable
        )
        try:
            yield guard
        finally:
            guard.remove()
            self.guard_record.unlink()
            sync_directory(self.home)

    def clear_temporary_guard(self):
        for path in (self.guard_record, self.guard_record.with_suffix(".json.new")):
            if path.is_symlink() or path.exists():
                local_file(path)
                if path == self.guard_record:
                    record = json.loads(path.read_text())
                    require(
                        record["project"] == self.project
                        and re.fullmatch("[0-9a-f]{24}", record["token"])
                        and re.fullmatch("sha256:[0-9a-f]{64}", record["image"])
                        and isinstance(record["writable"], bool)
                        and set(record["volumes"])
                        <= {f"{self.project}_{key}" for key in VOLUMES},
                        "Registro do guarda incompatível.",
                    )
                    guard = VolumeGuard(
                        self,
                        record["token"],
                        record["image"],
                        record["volumes"],
                        writable=record["writable"],
                    )
                    guard.find()
                    guard.remove()
                path.unlink()
                sync_directory(self.home)

    def with_volume_guard(self, volumes, verify, action, markers=None, *, writable):
        with self.temporary_guard(volumes, writable=writable) as guard:
            guard.run(verify, action, markers)

    def check_volume_markers(self):
        def verify():
            self.base_matches(self.inventory())

        self.with_volume_guard(
            self.identity["volume"],
            verify,
            "check",
            self.volume_markers(),
            writable=False,
        )

    def reuse_proof(self, inventory):
        local_file(self.reuse)
        receipt = json.loads(self.reuse.read_text())
        volumes = inventory["volume"]
        require(
            receipt["project"] == self.project
            and set(receipt["volumes"]) == {f"{self.project}_{key}" for key in VOLUMES}
            and not inventory["container"]
            and not inventory["network"],
            "Recibo de reset ou inventário operacional divergente. Preserve o estado.",
        )
        detail = self.volume_difference(receipt["volumes"], volumes)
        require(
            not detail,
            f"Reconstrução bloqueada, volumes retidos {detail}. Preserve o recibo e consulte o runbook.",
        )
        observed = self.volume_birth(volumes)
        require(
            matches_volume_generation(receipt.get("volume_birth"), observed),
            "Recibo sem prova da geração dos volumes, ou prova divergente. Preserve o recibo.",
        )
        return volumes, observed

    def volume_birth(self, volumes):
        """Observe device and birth together for checks within this invocation."""
        paths = [str(self.docker_root / "volumes" / name / "_data") for name in volumes]
        evidence = self.run(
            ["env", "TZ=UTC", "stat", "--printf=%d %i %w\\n", *paths],
            "Geração dos diretórios de volume",
        ).splitlines()
        result = {}
        for name, line in zip(volumes, evidence, strict=True):
            device, inode, birth = line.split(" ", 2)
            require(
                birth != "-" and int(inode) == volumes[name][1],
                f"Geração física não comprovada: {name}.",
            )
            result[name] = [int(device), birth]
        return result

    def volume_difference(self, expected, actual):
        missing = sorted(expected.keys() - actual.keys())
        changed = sorted(
            name for name, proof in actual.items() if expected.get(name) != proof
        )
        return ", ".join(
            detail
            for detail in (
                "ausentes: " + ", ".join(missing) if missing else "",
                "substituídos ou não previstos: " + ", ".join(changed)
                if changed
                else "",
            )
            if detail
        )

    def recover_networks(self, inventory):
        if len(inventory["network"]) != len(NETWORKS) or self.stale_network_containers:
            print(
                "Redes Compose ausentes ou substituídas. Recuperando conexões.",
                flush=True,
            )
            for name in sorted(self.stale_network_containers):
                identifier = inventory["container"][name][0]
                require(
                    self.docker("inspect", "--format", "{{.State.Running}}", identifier)
                    == "false",
                    f"Contêiner iniciou durante a recuperação de rede: {name}.",
                )
                # Docker refuses removal of a running container without --force.
                self.docker("container", "rm", identifier, label=f"Reconexão de {name}")
            return self.inventory()
        return inventory

    def check_cluster(self):
        """Read the retained cluster identifier without running its entrypoint."""
        try:
            result = self.docker(
                "run",
                "--rm",
                "--network",
                "none",
                "--pull",
                "never",
                "--read-only",
                "--user",
                "0:0",
                "--entrypoint",
                "pg_controldata",
                "--mount",
                f"type=bind,src={self.volume_paths['postgres']},dst=/cluster,readonly",
                POSTGRES_IMAGE,
                "/cluster/18/docker",
                label="Identidade física PostgreSQL",
            )
        except Failure:
            raise StateMismatch(MISMATCH) from None
        found = re.search(
            r"^Database system identifier:\s+(\d+)$", result, re.MULTILINE
        )
        mismatch(found is not None)
        if self.identity and self.identity.get("database"):
            mismatch(found[1] == self.identity["database"][0])

    def db(self, sql):
        row = self.running.get("postgres")
        require(
            row and row["State"].get("Health", {}).get("Status") == "healthy",
            "PostgreSQL indisponível.",
        )
        # The service address exercises PostgreSQL password authentication.
        # The stock image can trust clients on its own loopback interface.
        try:
            return self.docker(
                "exec",
                "-i",
                row["Id"],
                "sh",
                "-c",
                "IFS= read -r PGPASSWORD; export PGPASSWORD PGCONNECT_TIMEOUT=5; "
                'exec psql -XAtw -v ON_ERROR_STOP=1 -h postgres -U clarus_admin -d clarus_local "$@"',
                "psql",
                "-c",
                sql,
                input=self.values["DEMO_DB_ADMIN_PASSWORD"] + "\n",
                label="Validação PostgreSQL",
                timeout=12,
            )
        except Failure:
            raise StateMismatch(MISMATCH) from None

    def db_proof(self):
        raw = self.db(
            "SELECT json_build_array((pg_control_system()).system_identifier::text, oid::text, "
            "shobj_description(oid,'pg_database'), to_regclass('public.django_migrations') IS NOT NULL, "
            "to_regclass('public.institutions_institution') IS NOT NULL, "
            "to_regclass('public.accounts_user') IS NOT NULL) "
            "FROM pg_database WHERE datname = current_database()"
        )
        return json.loads(raw)

    def journal(self, *, legacy=False):
        mismatch("state" in self.volume_paths)
        steps = read_journal(
            self.volume_paths["state"] / STATE.name,
            self.identity["installation"] if self.identity else "",
            self.values["DEMO_SECRET_KEY"],
            legacy=legacy,
        )
        if self.identity and self.identity.get("seeded"):
            mismatch(len(steps) == len(STEPS))
        return steps

    def validate_database(self):
        system, oid, comment, _, _, _ = self.db_proof()
        mismatch(
            [system, oid] == self.identity.get("database")
            and comment == "clarus-demo:" + self.identity["installation"]
        )
        return self.journal()

    def port_check(self):
        ingress = self.running.get("ingress")
        if ingress and ingress["State"]["Running"]:
            return
        for port in self.ports:
            try:
                with socket.socket() as probe:
                    # Match the ingress port publisher when old HTTP sessions are
                    # still in TIME_WAIT after a stop or reset.
                    probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                    probe.bind(("127.0.0.1", port))
                    probe.listen(1)
            except OSError:
                raise Failure(f"Porta local ocupada: {port}.") from None

    def validate_model(self):
        model = self.compose_model
        require(
            model.get("name") == self.project
            and set(model.get("services", {})) == set((*SERVICES, *ONESHOTS))
            and set(model.get("volumes", {})) == set(VOLUMES)
            and set(model.get("networks", {})) == set(NETWORKS),
            "Configuração Compose fora do escopo.",
        )
        for kind, keys in (("volumes", VOLUMES), ("networks", NETWORKS)):
            require(
                all(
                    model[kind][k]["name"] == f"{self.project}_{k}"
                    and not (
                        model[kind][k].get("external")
                        or model[kind][k].get("driver_opts")
                        and kind == "volumes"
                    )
                    for k in keys
                ),
                "Configuração Compose compartilha recursos externos.",
            )
        require(
            all(
                mount.get("volume", {}).get("nocopy") is True
                and mount["source"] in VOLUMES
                for service in model["services"].values()
                for mount in service.get("volumes", [])
                if mount["type"] == "volume"
            ),
            "Montagem de volume com cópia inicial recusada.",
        )
        for key, network in model["networks"].items():
            expected = (
                {"com.docker.network.bridge.gateway_mode_ipv4": "isolated"}
                if key == "default"
                else {}
            )
            require(
                network.get("internal", False) == (key == "default")
                and network.get("driver", "bridge") == "bridge"
                and network.get("enable_ipv4", True)
                and not any(
                    network.get(option)
                    for option in ("attachable", "enable_ipv6", "ipam")
                )
                and network.get("driver_opts", {}) == expected,
                f"Configuração de rede Compose divergente: {key}.",
            )

    def legacy_anchors(self, journal):
        mismatch(len(journal) == len(STEPS))
        result = self.db(
            "SELECT id::text || ':' || slug FROM institutions_institution "
            "WHERE slug IN ('demo-universidade','demo-empresa') ORDER BY slug"
        ).splitlines()
        mismatch(
            result
            == [
                f"{journal[t + '/institution']['id']}:demo-{t}"
                for t in ("empresa", "universidade")
            ]
        )

    def bind(self, inventory, *, legacy_journal=None):
        system, oid, comment, migrated, institutes, accounts = self.db_proof()
        expected = "clarus-demo:" + self.identity["installation"]
        if self.identity["phase"] == "adopting":
            mismatch(migrated and institutes and accounts)
            if legacy_journal is not None:
                self.legacy_anchors(legacy_journal)
        else:
            mismatch(not (migrated or institutes or accounts))
            mismatch(
                not self.db("SELECT tablename FROM pg_tables WHERE schemaname='public'")
            )
        mismatch(comment in (None, expected))
        pair = [system, oid]
        mismatch(self.identity.get("database", pair) == pair)
        for kind, keys in (("volume", VOLUMES), ("network", NETWORKS)):
            require(
                set(inventory[kind]) == {f"{self.project}_{key}" for key in keys},
                f"Inventário incompleto: {kind}.",
            )
        mismatch(
            self.identity.get("volume", inventory["volume"]) == inventory["volume"]
        )
        self.identity["volume"] = inventory["volume"]
        self.identity.update(database=pair, credentials=self.credentials())
        self.save_identity()
        if comment is None:
            self.db(f"COMMENT ON DATABASE clarus_local IS '{expected}'")
        self.phase(
            "propriedade do journal", "run", "--rm", "-T", "--no-deps", "state-owner"
        )
        self.phase(
            "identidade do journal",
            "run",
            "--rm",
            "-T",
            "--no-deps",
            "bootstrap",
            "python",
            "/opt/clarus-demo/bootstrap.py",
            "--adopt" if legacy_journal is not None else "--initialize",
        )
        self.validate_database()
        self.identity["phase"] = "bound"
        self.identity["config"] = digest(self.config)
        self.save_identity()

    def phase(self, label, *args, **kwargs):
        print(f"ETAPA {label}", flush=True)
        return self.compose(*args, label=label, timeout=220, **kwargs)

    def select_release(self, release):
        tree = demo_release.verify(self.release_base, release)
        self.release = release
        self.legacy = False
        self.config = tree / "compose.demo.yaml"
        self.origin_config = self.config
        self.project_directory = tree
        self.environment["DEMO_IMAGE"] = release["tag"]
        self.environment["DEMO_VCS_REF"] = "content-" + release["content"]
        self.image_id()

    def select_legacy(self):
        # E2 bound metadata predated release bundles. Its Compose origin
        # remains the original checkout for inspection of existing containers.
        release = demo_release.snapshot(
            ROOT,
            self.release_base,
            disposable=self.disposable,
            revision=demo_release.E2,
        )
        tree = demo_release.verify(self.release_base, release)
        self.config = tree / "compose.demo.yaml"
        self.origin_config = CONFIG
        self.project_directory = ROOT
        self.legacy = True
        require(
            self.identity["config"] == digest(self.config)
            or {self.identity["config"], digest(self.config)} == NOCOPY_CONFIGS,
            "Identidade legada fora da transição E2 autorizada.",
        )
        return release

    def build_demo_image(self):
        release = demo_release.snapshot(
            ROOT, self.release_base, disposable=self.disposable
        )
        tree = demo_release.verify(self.release_base, release)
        tag = "clarus:" + self.project + "-" + release["content"]
        # Never rebuild an already bound tag. Build from the captured tree,
        # then compare all application files actually copied to the image.
        self.docker(
            "build",
            "--pull=false",
            "--build-arg",
            "VCS_REF=content-" + release["content"],
            "-t",
            tag,
            str(tree),
            label="Construção da versão",
            timeout=900,
        )
        identifier = self.docker(
            "image",
            "inspect",
            "--format",
            "{{.Id}}",
            tag,
            label="Identidade da imagem construída",
        )
        self.verify_image_sources(identifier, tree)
        demo_release.verify(self.release_base, release)
        return release | {"image": identifier, "tag": tag}

    def verify_image_sources(self, identifier, tree):
        script = (
            "import hashlib,json,pathlib; root=pathlib.Path('/app'); "
            "files={p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() "
            "for d in ('apps','config') for p in (root/d).rglob('*') "
            "if p.is_file() and '__pycache__' not in p.parts}; "
            "files.update({n:hashlib.sha256((root/n).read_bytes()).hexdigest() "
            "for n in ('manage.py','gunicorn.conf.py')}); print(json.dumps(files))"
        )
        actual = json.loads(
            self.docker(
                "run",
                "--rm",
                "--network",
                "none",
                "--read-only",
                "--entrypoint",
                "python",
                identifier,
                "-B",
                "-c",
                script,
                label="Verificação do conteúdo da imagem",
                timeout=90,
            )
        )
        require(
            actual == demo_release.image_sources(tree),
            "Conteúdo da imagem difere da versão.",
        )

    def adopt_release(self, release):
        self.select_release(release)
        self.identity["release"] = release
        self.identity["config"] = digest(self.config)
        self.save_identity()
        if self.password_path.exists():
            self.refresh_model()

    def inspect_upgrade_source(self, inventory):
        allowed = None

        def verify():
            current = self.inventory()
            self.base_matches(current)
            require(
                current == inventory, "Inventário mudou durante diagnóstico de origem."
            )
            require(
                len(current["container"]) == len(SERVICES)
                and all(
                    not row["State"]["Running"] and not row["State"]["Restarting"]
                    for service, row in self.running.items()
                    if service != allowed
                ),
                "Escritores ativos durante diagnóstico de origem.",
            )

        for service in ("worker", "reconciler"):
            require(
                self.running[service]["State"]["ExitCode"] == 0,
                f"Encerramento de {service} sem confirmação.",
            )
        try:
            allowed = "postgres"
            self.start_services("diagnóstico de origem PostgreSQL", verify, "postgres")
            self.validate_database()
            schema = self.db(
                "SELECT name FROM django_migrations WHERE app='documents' ORDER BY name"
            ).splitlines()
            require(
                schema and schema[-1].startswith("0009_"),
                "Schema de origem não qualificado.",
            )
            # Compare the complete schema and migration history before allowing
            # cancellation, including changes not recorded in django_migrations.
            migrations = self.db(
                "SELECT app || ':' || name FROM django_migrations ORDER BY app, name"
            )
            definition = self.docker(
                "exec",
                "-i",
                self.running["postgres"]["Id"],
                "sh",
                "-c",
                "IFS= read -r PGPASSWORD; export PGPASSWORD PGCONNECT_TIMEOUT=5; "
                "exec pg_dump -w -h postgres -U clarus_admin -d clarus_local "
                "--schema-only --restrict-key=ClarusUpgradeSchema",
                input=self.values["DEMO_DB_ADMIN_PASSWORD"] + "\n",
                label="Prova do schema de origem",
                timeout=60,
            )
            schema_hash = hashlib.sha256(
                json.dumps([migrations, definition]).encode()
            ).hexdigest()
        finally:
            self.docker("stop", self.running["postgres"]["Id"], timeout=200)
        try:
            allowed = "broker"
            self.start_services("diagnóstico do broker", verify, "broker")
            broker_id = self.running["broker"]["Id"]
            broker = {}
            for label, command in (
                ("queued", ["LLEN", "celery"]),
                ("unacked", ["HLEN", "unacked"]),
                ("unacked_index", ["ZCARD", "unacked_index"]),
            ):
                broker[label] = int(
                    self.docker(
                        "exec",
                        broker_id,
                        "valkey-cli",
                        "--raw",
                        *command,
                        label="Contagem de mensagens persistidas",
                    )
                )
        finally:
            self.docker("stop", self.running["broker"]["Id"], timeout=200)
        allowed = None
        verify()
        require(not self.active_containers, "Origem ainda ativa.")
        print("Broker (fila padrão e entregas não confirmadas): " + json.dumps(broker))
        return broker, schema, schema_hash

    def sign_upgrade(self, plan):
        body = {key: value for key, value in plan.items() if key != "mac"}
        plan["mac"] = demo_backup.signature(self, body)

    def verify_upgrade_plan(self, plan):
        body = {key: value for key, value in plan.items() if key != "mac"}
        require(
            isinstance(plan.get("mac"), str)
            and hmac.compare_digest(plan["mac"], demo_backup.signature(self, body)),
            "Plano de upgrade sem autenticação ou divergente. Preserve o estado.",
        )
        mac, archives = demo_backup.verify_archives(
            self, Path(plan["backup"]), proof=plan["proof"]
        )
        require(mac == plan["backup_mac"], "Backup autorizado do plano divergente.")
        require(
            plan["proof"]["installation"] == self.identity["installation"]
            and plan["proof"]["project"] == self.project
            and plan["proof"]["database"] == self.identity["database"]
            and plan["proof"]["credentials"] == self.credentials(),
            "Identidade do plano divergente.",
        )
        metadata = Path(plan["metadata"])
        for name in LOCAL_FILES:
            path = metadata / name
            local_file(path)
            require(
                digest(path) == plan["metadata_hashes"][name],
                "Metadados da origem do upgrade divergentes.",
            )
        return archives

    def verify_prepared_upgrade(self, plan, inventory):
        require(
            plan["phase"] == "prepared" and self.legacy,
            "Plano de upgrade incompatível ou migration possivelmente iniciada.",
        )
        archives = self.verify_upgrade_plan(plan)
        require(
            demo_backup.identity_proof(self) | {"source_release": plan["source"]}
            == plan["proof"],
            "Identidade da origem do upgrade divergente.",
        )
        original = json.loads((Path(plan["metadata"]) / "identity.json").read_text())
        require(
            original
            == {key: value for key, value in self.identity.items() if key != "upgrade"},
            "Identidade local da origem divergente.",
        )
        source_tree = demo_release.verify(self.release_base, plan["source"])
        demo_release.verify(self.release_base, plan["target"])
        require(
            self.image_id() == plan["source"]["image"], "Imagem de origem divergente."
        )
        self.verify_image_sources(plan["source"]["image"], source_tree)
        self.check_cluster()
        self.journal()
        self.verify_upgrade_inventory(plan, inventory)
        return archives

    def verify_upgrade_inventory(self, plan, inventory):
        self.base_matches(inventory)
        require(not self.active_containers, "Upgrade interrompido com serviços ativos.")
        self.assert_subset(
            {"container": inventory["container"], "network": inventory["network"]},
            {"container": plan["containers"], "network": plan["networks"]},
        )
        require(
            all(
                row["Image"] == plan["source"]["image"]
                for service, row in self.running.items()
                if service not in ("postgres", "broker", "cache")
            ),
            "Contêineres de origem divergentes.",
        )

    def upgrade_differences(self, guard, archives, verify):
        differences = []
        for name, expected in sorted(archives.items()):
            verify()
            if demo_backup.stream(guard, name, "archive") != expected:
                differences.append(name)
        verify()
        return differences

    def cancel_upgrade(self, inventory):
        require(
            self.identity and self.identity.get("upgrade"),
            "Nenhum plano de upgrade para cancelar.",
        )
        plan = self.identity["upgrade"]
        archives = self.verify_prepared_upgrade(plan, inventory)
        expected = f"CANCEL-UPGRADE {self.project} {plan['target']['content']}"
        require(
            self.disposable or sys.stdin.isatty(),
            "Cancelamento principal exige terminal interativo.",
        )
        print(f"Digite {expected} para confirmar.", flush=True)
        require(sys.stdin.readline().rstrip("\n") == expected, "Cancelamento recusado.")

        def verify():
            current = self.inventory()
            self.verify_upgrade_inventory(plan, current)
            require(current == inventory, "Inventário mudou durante cancelamento.")

        with self.temporary_guard(inventory["volume"], writable=False) as guard:
            guard.run(verify, "check", self.volume_markers())
            differences = self.upgrade_differences(guard, archives, verify)
        if differences:
            # A stale backup may be abandoned only after independently proving
            # that the original schema and migration history are still present.
            require(
                set(self.running) == set(SERVICES),
                "Backup desatualizado e origem incompleta. Estado da migration ambíguo.",
            )
            _, schema, schema_hash = self.inspect_upgrade_source(inventory)
            require(
                schema == plan["schema"] and schema_hash == plan["schema_hash"],
                "Schema ou histórico de migrations alterado. Cancelamento recusado.",
            )
        verify()
        plan["phase"] = "cancelled"
        self.sign_upgrade(plan)
        # Keep earlier authenticated records, oldest first, in the same write.
        previous = self.identity.get("last_cancelled_upgrade")
        if previous:
            self.identity.setdefault("cancelled_upgrades", []).append(previous)
        self.identity["last_cancelled_upgrade"] = self.identity.pop("upgrade")
        self.save_identity()
        print(
            "Upgrade cancelado; dados e backup preservados. Use o operador E2 da origem."
        )

    def upgrade(self, inventory):
        require(
            self.identity
            and self.identity["phase"] == "bound"
            and self.identity.get("seeded"),
            "Upgrade exige instalação E2 vinculada e concluída.",
        )
        self.base_matches(inventory)
        self.credentials()
        self.journal()
        plan = self.identity.get("upgrade")
        if plan and plan["phase"] == "deploying":
            # Schema may already have changed. Only the recorded destination
            # can be resumed; the source is never selected automatically.
            require(self.release == plan["target"], "Destino do upgrade divergente.")
            self.verify_upgrade_plan(plan)
            self.up(inventory)
            return
        # Fail before stopping a healthy source or comparing a prepared backup.
        self.port_check()
        if plan is None:
            require(self.legacy, "Transição autorizada nesta etapa: E2 para E4.")
            source = self.select_legacy()
            source_tree = demo_release.verify(self.release_base, source)
            source_id = self.image_id()
            require(set(self.running) == set(SERVICES), "Origem E2 incompleta.")
            require(
                all(
                    row["Image"] == source_id
                    for name, row in self.running.items()
                    if name not in ("postgres", "broker", "cache")
                ),
                "Contêineres E2 com imagens divergentes.",
            )
            self.verify_image_sources(source_id, source_tree)
            source = source | {
                "image": source_id,
                "tag": self.environment["DEMO_IMAGE"],
            }
            target = self.build_demo_image()
            target_tree = demo_release.verify(self.release_base, target)
            for path in (
                "backend/apps/documents/tasks.py",
                "backend/config/celery.py",
                "backend/config/settings/base.py",
            ):
                require(
                    digest(source_tree / path) == digest(target_tree / path),
                    "Interface de mensagens não qualificada para upgrade.",
                )
            approved = demo_release.snapshot(
                ROOT,
                self.release_base,
                disposable=self.disposable,
                revision="c17575858d4a9f51da1b6fb4bd3ebb050b5f0af3",
            )
            approved_tree = demo_release.verify(self.release_base, approved)
            require(
                demo_release.migration_inventory(target_tree)
                == demo_release.migration_inventory(approved_tree),
                "Plano de migrations difere da E3 aprovada.",
            )
            expected = f"UPGRADE {self.project} {target['content']}"
            print(
                f"Origem {source['revision']} {source_id}\nDestino {target['content']} {target['image']}"
            )
            require(
                self.disposable or sys.stdin.isatty(),
                "Upgrade principal exige terminal interativo.",
            )
            print(f"Digite {expected} para confirmar.", flush=True)
            require(sys.stdin.readline().rstrip("\n") == expected, "Upgrade cancelado.")
            # Stop admission and periodic publication before allowing the worker
            # to finish. Never purge the persistent broker.
            self.down(self.inventory())
            inventory = self.inventory()
            require(not self.active_containers, "Serviços ainda ativos.")
            broker, schema, schema_hash = self.inspect_upgrade_source(inventory)

            # The backup starts PostgreSQL briefly to validate its identity.
            # Every other service must retain the stopped generation diagnosed above.
            def stopped_generations():
                return {
                    service: (row["State"]["StartedAt"], row["State"]["FinishedAt"])
                    for service, row in self.running.items()
                    if service != "postgres"
                }

            generations = stopped_generations()
            self.backup_directory = self.release_base / (
                "backup-" + secrets.token_hex(12)
            )
            # The backup is outside the checkout and installation state.
            proof = demo_backup.identity_proof(self) | {"source_release": source}
            demo_backup.backup(self, inventory, source_release=source)
            require(
                self.inventory() == inventory
                and not self.active_containers
                and stopped_generations() == generations,
                "Origem voltou a operar durante o backup. Novo upgrade exigido.",
            )
            # Keep the exact local E2 state separately from the volume archives.
            metadata = self.backup_directory.with_name(
                self.backup_directory.name + "-local"
            )
            metadata.mkdir(mode=0o700)
            for name in LOCAL_FILES:
                atomic_write(metadata / name, (self.home / name).read_text())
            require(
                self.credentials()
                == {name: digest(metadata / name) for name in LOCAL_FILES[:2]},
                "Cópia local de credenciais divergente.",
            )
            mac, _ = demo_backup.verify_archives(
                self, self.backup_directory, proof=proof
            )
            plan = {
                "phase": "prepared",
                "source": source,
                "target": target,
                "backup": str(self.backup_directory),
                "backup_mac": mac,
                "proof": proof,
                "containers": inventory["container"],
                "networks": inventory["network"],
                "broker": broker,
                "schema": schema,
                "schema_hash": schema_hash,
                "metadata": str(metadata),
                "metadata_hashes": {
                    name: digest(metadata / name) for name in LOCAL_FILES
                },
            }
            self.sign_upgrade(plan)
            self.identity["upgrade"] = plan
            self.save_identity()
        archives = self.verify_prepared_upgrade(plan, inventory)
        target = plan["target"]
        require(
            self.docker("image", "inspect", "--format", "{{.Id}}", target["tag"])
            == target["image"],
            "Imagem de destino divergente.",
        )
        self.verify_image_sources(
            target["image"], demo_release.verify(self.release_base, target)
        )
        with self.temporary_guard(inventory["volume"], writable=False) as guard:

            def verify():
                current = self.inventory()
                self.verify_upgrade_inventory(plan, current)
                return current

            guard.run(verify, "check", self.volume_markers())
            differences = self.upgrade_differences(guard, archives, verify)
            require(
                not differences,
                "Backup autorizado desatualizado: "
                + ", ".join(differences)
                + ". Cancele o plano antes de um novo upgrade.",
            )
            self.port_check()
            for name, proof in inventory["container"].items():
                verify()
                self.docker("container", "rm", proof[0], label=f"Retirada de {name}")
            require(not verify()["container"], "Contêineres de origem ainda presentes.")
            differences = self.upgrade_differences(guard, archives, verify)
            require(
                not differences,
                "Estado mudou durante a retirada da origem. Preserve o plano.",
            )
            require(not verify()["container"], "Contêineres de origem ainda presentes.")
            # A busy port must leave the plan prepared, where it can be resumed
            # or cancelled. Only later failures may leave it in deploying.
            self.port_check()
            print("Backup autorizado corresponde aos cinco volumes, inclusive broker.")
            plan["phase"] = "deploying"
            self.sign_upgrade(plan)
            self.adopt_release(plan["target"])
        self.up(self.inventory())

    def provision_volumes(self):
        token = self.identity["installation"]
        label = "org.clarus.demo.installation"
        for key in VOLUMES:
            name = f"{self.project}_{key}"
            current = self.inventory()["volume"]
            if name not in current:
                self.docker(
                    "volume",
                    "create",
                    "--label",
                    f"{LABEL}project={self.project}",
                    "--label",
                    f"{LABEL}volume={key}",
                    "--label",
                    f"{label}={token}",
                    name,
                    label=f"Provisionamento de {name}",
                )
            require(
                self.inventory()["volume"].get(name, [None, None, {}])[-1].get(label)
                == token,
                f"Volume sem prova de provisionamento: {name}. Preserve o recurso.",
            )
        volumes = self.inventory()["volume"]
        require(
            len(volumes) == len(VOLUMES)
            and all(proof[-1].get(label) == token for proof in volumes.values()),
            "Volumes de provisionamento divergentes.",
        )
        return volumes

    def start_services(self, label, verify, *services):
        print(f"ETAPA {label}", flush=True)
        verify()
        require(
            all(service in self.running for service in services),
            "Contêiner preparado ausente.",
        )
        identifiers = [self.running[service]["Id"] for service in services]
        self.docker("start", *identifiers, label=label, timeout=80)
        deadline = time.monotonic() + 220
        while time.monotonic() < deadline:
            rows = json.loads(self.docker("container", "inspect", *identifiers))
            states = [row["State"] for row in rows]
            require(
                all(state["Running"] for state in states),
                f"{label}: serviço encerrou durante o início.",
            )
            if all(
                state.get("Health", {}).get("Status", "healthy") == "healthy"
                for state in states
            ):
                verify()
                return
            time.sleep(0.5)
        raise Failure(f"{label}: tempo de prontidão esgotado.")

    def up(self, inventory):
        self.port_check()
        if self.identity:
            phase = self.identity["phase"]
            require(
                phase in ("new", "adopting", "bound"), "Fase de inicialização inválida."
            )
            if "volume" in self.identity:
                self.base_matches(inventory)
        elif self.reuse.exists():
            volumes, birth = self.reuse_proof(inventory)
        elif any(inventory.values()):
            raise Failure(
                "Instalação E1 sem vínculo. Conclua a adoção pelo operador E2 aprovado."
            )
        else:
            require(
                not any((self.home / name).exists() for name in LOCAL_FILES[:2]),
                "Credenciais sem identidade. Restaure o marcador ou preserve os arquivos separadamente.",
            )
            self.new_identity()

        if self.legacy:
            raise Failure(
                "Instalação E2 sem versão vinculada. Execute up --upgrade com autorização."
            )
        if not self.release:
            release = self.build_demo_image()
            if self.identity is None:
                # Reset with retained, empty volumes.
                self.new_identity(volumes=volumes, birth=volume_generation(birth))
            self.adopt_release(release)
        else:
            self.image_id()
        if self.identity:
            volumes = self.identity.get("volume")
            if volumes is None:
                if self.identity["phase"] == "adopting":
                    # An E2 adoption interrupted before recording the E1 volumes.
                    mismatch(set(self.volume_paths) == set(VOLUMES))
                    volumes = inventory["volume"]
                else:
                    require(
                        self.identity["phase"] == "new", "Prova dos volumes ausente."
                    )
                    volumes = self.provision_volumes()
            birth = self.volume_birth(volumes)
            if "volume_birth" in self.identity:
                require(
                    matches_volume_generation(self.identity["volume_birth"], birth),
                    "DEMO_VOLUME_MISMATCH: geração física dos volumes divergente.",
                )

        def verify():
            current = self.inventory()
            require(
                current["volume"] == volumes,
                "Volumes preparados ausentes ou substituídos. Preserve os recursos e consulte o runbook.",
            )
            require(
                self.volume_birth(volumes) == birth,
                "Geração dos volumes preparados diverge. Nenhum volume novo será vinculado.",
            )
            return current

        with self.temporary_guard(volumes, writable=True) as guard:
            if self.identity and self.identity.get("volume_markers"):
                guard.run(verify, "check", self.volume_markers())
            elif self.identity is None or (
                self.identity["phase"] == "new"
                and not self.identity.get("startup_ready")
            ):
                guard.run(verify, "empty")
            else:
                guard.run(verify, "pin")
            if self.identity is None:
                self.new_identity(volumes=volumes, birth=volume_generation(birth))
            elif "volume_birth" not in self.identity:
                self.identity["volume"] = volumes
                self.identity["volume_birth"] = volume_generation(birth)
                self.save_identity()
            self.up_with_volumes(guard, verify)

    def up_with_volumes(self, guard, verify):
        pending = self.identity["phase"]
        if pending == "new":
            self.generate()
        self.credentials()
        self.validate_model()
        legacy_journal = None
        if pending == "bound":
            self.journal()
        elif pending == "adopting":
            try:
                self.journal()
            except StateMismatch:
                legacy_journal = self.journal(legacy=True)
        else:
            journal = self.volume_paths["state"] / STATE.name
            if journal.exists() or journal.is_symlink():
                self.journal()
        if pending != "new":
            self.check_cluster()
        self.recover_networks(verify())
        for service in ("ingress", "api", "reconciler", "worker"):
            row = self.running.get(service)
            if row and row["State"]["Running"]:
                verify()
                self.docker(
                    "stop", row["Id"], label=f"Parada coordenada {service}", timeout=200
                )
        # Compose can recreate outdated containers, but creation cannot copy
        # image contents into a named volume. All five references stay held by
        # the guard until the last verified container (including jobs) starts.
        self.phase(
            "recursos da instalação",
            "create",
            "--no-build",
            "--pull",
            "never",
            *SERVICES,
        )
        verify()
        prepared = {service: row["Id"] for service, row in self.running.items()}
        require(set(prepared) == set(SERVICES), "Contêineres preparados incompletos.")
        for service, row in self.running.items():
            mounts = row["HostConfig"].get("Mounts") or []
            named_targets = {
                m["Destination"] for m in row["Mounts"] if m["Type"] == "volume"
            }
            require(
                named_targets
                == {
                    m["Target"]
                    for m in mounts
                    if m["Type"] == "volume"
                    and m.get("VolumeOptions", {}).get("NoCopy")
                },
                f"Configuração efetiva de cópia inicial divergente: {service}.",
            )

        def verify_prepared():
            current = verify()
            require(
                {service: row["Id"] for service, row in self.running.items()}
                == prepared,
                "Os IDs dos contêineres preparados mudaram. Execute up para revalidar.",
            )
            return current

        if pending == "new":
            self.identity["startup_ready"] = True
            self.save_identity()
            guard.run(verify_prepared, "prepare-media")
        self.start_services("PostgreSQL", verify_prepared, "postgres")
        if pending == "bound":
            self.validate_database()
        else:
            self.bind(verify_prepared(), legacy_journal=legacy_journal)
        for service in ("ingress", "api", "reconciler", "worker"):
            self.phase("parada coordenada " + service, "stop", service)
        self.start_services("broker e cache", verify_prepared, "broker", "cache")
        applying = not self.identity.get("seeded") or self.identity.get("upgrade")
        if applying:
            for service in ("migrate", "grants"):
                self.phase(service, "run", "--rm", "-T", "--no-deps", service)
        self.phase(
            "migration check",
            "run",
            "--rm",
            "-T",
            "--no-deps",
            "migrate",
            "python",
            "manage.py",
            "migrate",
            "--check",
        )
        self.phase(
            "grants check",
            "run",
            "--rm",
            "-T",
            "--no-deps",
            "grants",
            "--set=verify_only=1",
            "--file=/opt/clarus-postgres/grants.sql",
        )
        self.phase(
            "pre-readiness",
            "run",
            "--rm",
            "-T",
            "--no-deps",
            "api",
            "python",
            "manage.py",
            "readiness",
        )
        self.phase(
            "reconcile dry-run",
            "run",
            "--rm",
            "-T",
            "--no-deps",
            "api",
            "python",
            "manage.py",
            "reconcile_jobs",
            "--dry-run",
        )
        self.start_services("worker", verify_prepared, "worker")
        self.start_services("reconciliador", verify_prepared, "reconciler")
        self.start_services("API", verify_prepared, "api")
        self.phase("readiness", "exec", "-T", "api", "python", "manage.py", "readiness")
        self.phase(
            "bootstrap", "run", "--rm", "-T", "--no-deps", "bootstrap", report=True
        )
        mismatch(len(self.journal()) == len(STEPS))
        self.identity["seeded"] = True
        if not self.identity.get("volume_markers"):
            guard.run(verify_prepared, "mark", self.volume_markers())
            self.identity["volume_markers"] = True
        if self.reuse.exists():
            local_file(self.reuse)
            self.reuse.unlink()
            sync_directory(self.home)
        self.save_identity()
        if self.identity.get("upgrade"):
            # Verify the application on its private network before reopening admission.
            self.phase(
                "verify", "run", "--rm", "-T", "--no-deps", "verify", report=True
            )
        self.start_services("ingress", verify_prepared, "host-page", "ingress")
        require(self.service_status(), "Inicialização incompleta. Consulte status.")
        if self.identity.get("upgrade"):
            self.host_checks()
            self.identity["last_upgrade"] = self.identity.pop("upgrade")
            self.identity["last_upgrade"]["phase"] = "completed"
            self.sign_upgrade(self.identity["last_upgrade"])
        self.identity["config"] = digest(self.config)
        self.identity.pop("network", None)
        self.identity.pop("startup_ready", None)
        self.save_identity()
        api, host = self.ports
        print(
            f"Clarus http://localhost:{api}/login/\nDjango Admin http://localhost:{api}/admin/\n"
            f"Sites com Widget http://localhost:{host}/\nCredenciais {self.home / 'credentials.txt'}"
        )

    def service_status(self, *, probe_worker=True):
        ok = True
        for name in SERVICES:
            row = self.running.get(name)
            if row is None:
                value = "ausente"
            else:
                state = row["State"]
                value = (
                    state.get("Health", {}).get("Status", state["Status"])
                    if state["Running"]
                    else state["Status"]
                )
                if name == "worker" and state["Running"] and probe_worker:
                    try:
                        pong = self.compose(
                            "exec",
                            "-T",
                            "worker",
                            "sh",
                            "-c",
                            'exec celery -A config inspect --timeout=4 --destination="celery@$HOSTNAME" ping',
                            label="Worker",
                            timeout=12,
                        )
                        value = "healthy" if "pong" in pong else "sem resposta"
                    except Failure:
                        value = "sem resposta"
            print(f"{name:12} {value}")
            ok = ok and value in ("healthy", "running")
        return ok

    def status(self, inventory, *, verify=False):
        if self.identity is None and self.reuse.exists():
            self.reuse_proof(inventory)
            print("Reset concluído. O próximo up verificará os volumes retidos.")
            return not verify
        any_running = any(r["State"]["Running"] for r in self.running.values())
        if not any_running:
            print("Demo parada.")
        if inventory["volume"] and (
            len(inventory["network"]) != len(NETWORKS) or self.stale_network_containers
        ):
            print("Conexões Compose pendentes. Execute up para recuperar as redes.")
        healthy = self.service_status() if any_running else False
        if self.release and self.running.get("reconciler", {}).get("State", {}).get(
            "Running"
        ):
            try:
                self.phase(
                    "rotinas periódicas",
                    "exec",
                    "-T",
                    "reconciler",
                    "python",
                    "/opt/clarus/reconcile_periodic.py",
                    "--status",
                    report=True,
                )
            except Failure:
                print(
                    "Rotinas periódicas exigem diagnóstico: consulte logs e --status."
                )
        legacy_ready = False
        if self.identity and self.identity["phase"] == "bound":
            self.credentials()
            self.base_matches(inventory)
            journal = self.journal()
            row = self.running.get("postgres")
            if row and row["State"].get("Health", {}).get("Status") == "healthy":
                self.validate_database()
            else:
                print("Identidade do PostgreSQL NÃO EXECUTADA: banco indisponível.")
            print(f"Journal {len(journal)}/{len(STEPS)} etapas.")
            healthy = healthy and len(journal) == len(STEPS)
        elif inventory["volume"] or self.identity:
            self.credentials()
            if self.identity is None:
                self.journal(legacy=True)
                legacy_ready = healthy
                print(
                    "Identidade E1 ainda sem vínculo E2. Execute up para validar e vincular."
                )
            else:
                print("Bootstrap incompleto. Execute up para retomar.")
            healthy = False
        if legacy_ready:
            print("Serviços E1 saudáveis. Vínculo E2 pendente.")
        elif any_running:
            print(
                "Demo saudável."
                if healthy
                else "Demo parcialmente iniciada ou com falha."
            )
        if verify:
            return healthy
        return healthy or not any_running

    def host_checks(self):
        ingress = self.running["ingress"]
        forwarding = self.docker(
            "exec",
            ingress["Id"],
            "cat",
            "/proc/sys/net/ipv4/ip_forward",
            label="Encaminhamento do ingress",
        )
        host_config = ingress["HostConfig"]
        require(
            forwarding == "0"
            and host_config["ReadonlyRootfs"]
            and host_config["CapDrop"] == ["ALL"]
            and ingress["Config"]["User"] == "10001:10001",
            "Política do ingress divergente.",
        )
        for name, row in self.running.items():
            expected = {f"{self.project}_default"}
            if name == "ingress":
                expected.add(f"{self.project}_browser")
            require(
                set(row["NetworkSettings"]["Networks"]) == expected,
                f"Rede divergente: {name}.",
            )
            if name != "ingress":
                route = self.docker(
                    "exec",
                    row["Id"],
                    "cat",
                    "/proc/net/route",
                    label=f"Rota IPv4 de {name}",
                )
                require(
                    not any(
                        line.split()[1] == "00000000" for line in route.splitlines()[1:]
                    ),
                    f"Rota IPv4 externa em {name}.",
                )
        print(
            "APROVADA topologia sem gateway externo nas cargas e forwarding do ingress desabilitado."
        )
        for port, paths in zip(
            self.ports,
            (("/health/", "/login/"), ("/", "/universidade/", "/empresa/")),
            strict=True,
        ):
            for path in paths:
                connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                try:
                    connection.request(
                        "GET", path, headers={"Host": f"localhost:{port}"}
                    )
                    response = connection.getresponse()
                    require(
                        response.status == 200,
                        f"Ingress HTTP {port}{path}: {response.status}.",
                    )
                except (OSError, http.client.HTTPException):
                    raise Failure(f"Ingress HTTP indisponível em {port}.") from None
                finally:
                    connection.close()
        print("APROVADAS portas locais e rotas do ingress.")

    def verify(self, inventory):
        try:
            require(
                self.status(inventory, verify=True),
                "Serviços ou bootstrap incompletos.",
            )
            self.host_checks()
        except (Failure, StateMismatch):
            print("NÃO EXECUTADA calibração, política HTTP e isolamento institucional.")
            raise
        print(
            "NÃO EXECUTADA sonda ativa de egress com observador externo (ensaio descartável E1)."
        )
        print("NÃO EXECUTADO navegador (roteiro separado).")
        self.phase("verify", "run", "--rm", "-T", "--no-deps", "verify", report=True)
        print("APROVADAS verificações operacionais executadas.")

    @staticmethod
    def stop_order(containers):
        order = {
            service: i
            for i, service in enumerate(
                (
                    *ONESHOTS,
                    "ingress",
                    "host-page",
                    "api",
                    "reconciler",
                    "worker",
                    "cache",
                    "broker",
                    "postgres",
                )
            )
        }
        return sorted(containers, key=lambda name: order[containers[name][1]])

    def down(self, inventory):
        if inventory["volume"] and self.identity:
            self.credentials()
            if self.identity["phase"] == "bound":
                self.base_matches(inventory)
        if not inventory["container"]:
            print("Demo parada.")
            return
        # Fixed IDs avoid Compose interpreting external overrides or removing networks.
        for name in self.stop_order(inventory["container"]):
            identifier = inventory["container"][name][0]
            self.docker("stop", identifier, label=f"Parada de {name}", timeout=200)
        print("Demo parada. Volumes, credenciais e journal preservados.")

    def local_snapshot(self):
        entries = set(p.name for p in self.home.iterdir())
        entries.discard(self.plan.name)
        for receipt in (self.reuse, self.reuse.with_suffix(".json.new")):
            if receipt.name in entries:
                local_file(receipt)
                entries.remove(receipt.name)
        staged_plan = self.plan.with_suffix(".json.new")
        if staged_plan.name in entries:
            local_file(staged_plan)
            require(not self.plan.exists(), "Arquivo de plano temporário inesperado.")
            entries.remove(staged_plan.name)
        staging = {name + ".new" for name in LOCAL_FILES}
        require(
            entries <= set(LOCAL_FILES) | staging,
            "Arquivos locais fora do inventário autorizado.",
        )
        result = {}
        for name in sorted(entries):
            path = self.home / name
            local_file(path)
            info = path.stat()
            result[name] = [info.st_dev, info.st_ino, digest(path)]
        return result

    def reset_database(self, inventory):
        self.credentials()
        self.base_matches(inventory)
        self.journal()
        postgres = self.running.get("postgres")
        require(
            postgres
            and postgres["Name"].lstrip("/") not in self.stale_network_containers,
            "PostgreSQL sem contêiner ou rede válida. Execute up antes do reset.",
        )
        self.check_cluster()
        if postgres["State"]["Running"]:
            self.validate_database()
            return
        # Start only the exact existing database to check its database OID and
        # installation comment. Restore the original stopped state before consent.
        identifier = postgres["Id"]
        self.docker("start", identifier, label="Verificação da identidade PostgreSQL")
        try:
            deadline = time.monotonic() + 40
            while time.monotonic() < deadline:
                health = self.docker(
                    "inspect", "--format", "{{.State.Health.Status}}", identifier
                )
                if health == "healthy":
                    break
                time.sleep(0.4)
            self.inventory()
            self.validate_database()
        finally:
            self.docker(
                "stop",
                postgres["Id"],
                label="Parada da verificação PostgreSQL",
                timeout=200,
            )

    def require_config(self, expected):
        actual = digest(self.config)
        require(
            actual == expected or {actual, expected} == NOCOPY_CONFIGS,
            "Configuração Compose alterada. Revise antes de retomar.",
        )

    def assert_subset(self, current, original):
        for kind, entries in current.items():
            require(
                all(
                    original[kind].get(name) == proof for name, proof in entries.items()
                ),
                f"Inventário alterado em {kind}. Reset interrompido.",
            )

    def directory_id(self):
        safe_path(self.home)
        info = self.home.stat()
        return [info.st_dev, info.st_ino]

    def plan_proof(self):
        local_file(self.plan)
        info = self.plan.stat()
        return (info.st_dev, info.st_ino, digest(self.plan))

    def reset(self, inventory):
        directory = self.directory_id() if self.home.exists() else None
        birth = self.volume_birth(inventory["volume"]) if inventory["volume"] else {}
        if not self.plan.exists():
            require(
                self.identity and self.identity["phase"] == "bound",
                "Reset exige identidade E2 vinculada. Consulte o runbook.",
            )
            require(
                self.identity.get("volume_markers"),
                "Marcadores dos volumes ausentes. Execute up antes de reset.",
            )
            self.require_config(self.identity["config"])
            self.validate_model()
            hashes = dict(
                line.split()
                for line in self.compose(
                    "--profile",
                    "ops",
                    "config",
                    "--hash=*",
                    label="Identidade da configuração Compose",
                ).splitlines()
            )
            require(
                all(
                    hashes.get(name)
                    == row["Config"]["Labels"].get(LABEL + "config-hash")
                    for name, row in self.running.items()
                ),
                "Configuração dos serviços diverge do Compose autorizado.",
            )
            self.reset_database(inventory)
            self.check_volume_markers()
            plan = {
                "version": 2,
                "project": self.project,
                "home": str(self.home),
                "directory": directory,
                "root": str(ROOT),
                "ports": list(self.ports),
                "config": digest(self.config),
                "release": self.identity.get("release"),
                "installation": self.identity["installation"],
                "resources": inventory,
                "volume_birth": volume_generation(birth),
                "local": self.local_snapshot(),
                "guard": secrets.token_hex(12),
                "image": self.image_id(),
                "markers": self.volume_markers(),
            }
            continuing = False
        else:
            plan_identity = self.plan_proof()
            plan = json.loads(self.plan.read_text())
            continuing = True
            require(
                plan["version"] == 2
                and plan["project"] == self.project
                and plan["home"] == str(self.home)
                and plan["directory"] == directory
                and plan["root"] == str(ROOT)
                and plan["ports"] == list(self.ports)
                and re.fullmatch("[0-9a-f]{24}", plan["guard"])
                and re.fullmatch("sha256:[0-9a-f]{64}", plan["image"])
                and re.fullmatch("[0-9a-f]{32}", plan["installation"]),
                "Plano de reset incompatível.",
            )
            if self.identity:
                require(
                    self.identity["installation"] == plan["installation"],
                    "Instalação substituída.",
                )
        self.require_config(plan["config"])
        if "volume_birth" in plan:
            require(
                matches_volume_generation(plan["volume_birth"], birth),
                "Geração física dos volumes do plano diverge. Preserve o plano.",
            )
        local = self.local_snapshot()
        self.assert_subset(
            inventory | {"local": local}, plan["resources"] | {"local": plan["local"]}
        )
        print(
            f"{'Retomada de reset' if continuing else 'Reset'} de {self.project} em {self.home}."
        )
        for kind, resources in inventory.items():
            print(f"  {kind}  " + (", ".join(sorted(resources)) or "(nenhum)"))
        print("  arquivos  " + (", ".join(sorted(local)) or "(nenhum)"))
        print("Os dados da instalação serão perdidos.")
        expected = f"RESET {self.project}"
        if not sys.stdin.isatty() and not self.disposable:
            raise Failure("Reset da demo principal exige terminal interativo.")
        print(f"Digite {expected} para confirmar.", flush=True)
        if sys.stdin.readline().removesuffix("\n") != expected:
            raise Failure("Confirmação recusada. Reset cancelado.")
        require(
            directory == self.directory_id(),
            "Diretório de estado substituído após confirmação.",
        )
        if not continuing:
            self.require_config(plan["config"])
            require(
                inventory == self.inventory() and local == self.local_snapshot(),
                "Inventário mudou após a confirmação. Reset cancelado.",
            )
            self.reset_database(inventory)
            require(
                inventory == self.inventory() and local == self.local_snapshot(),
                "Inventário mudou após validar o banco. Reset cancelado.",
            )
            atomic_json(self.plan, plan)
            plan_identity = self.plan_proof()
        try:
            require(self.plan_proof() == plan_identity, "Plano de reset substituído.")
            self.remove(plan, birth)
        except (Failure, GuardError, OSError) as error:
            detail = (
                str(error)
                if isinstance(error, (Failure, GuardError))
                else "Falha de acesso ao estado."
            )
            raise Failure(
                f"Reset incompleto. Consulte status antes de retomar. {detail}"
            ) from None
        print(f"Reset concluído para {self.project}.")

    def remove(self, plan, birth):
        proof = plan["resources"]
        local = plan["local"]
        plan_identity = self.plan_proof()
        guard = self.reset_guard(plan)
        guard.find()
        self.guard_id = guard.identifier

        # Revalidate everything before each destructive operation. Immutable
        # container and network IDs are used for the corresponding Docker calls.
        def recheck():
            self.require_config(plan["config"])
            require(
                self.directory_id() == plan["directory"],
                "Diretório de estado substituído.",
            )
            require(self.plan_proof() == plan_identity, "Plano de reset substituído.")
            current = self.inventory()
            detail = self.volume_difference(proof["volume"], current["volume"])
            require(
                not detail,
                f"Volumes do plano {detail}. Preserve o plano e consulte o runbook.",
            )
            require(
                self.volume_birth(current["volume"]) == birth,
                "Geração operacional dos volumes mudou durante o reset. Preserve o plano.",
            )
            self.assert_subset(
                current | {"local": self.local_snapshot()}, proof | {"local": local}
            )
            return current

        recheck()
        for name in self.stop_order(proof["container"]):
            identifier = proof["container"][name][0]
            if name not in recheck()["container"]:
                continue
            self.docker("stop", identifier, label=f"Parada de {name}", timeout=200)
            recheck()
            self.docker("container", "rm", identifier, label=f"Remoção de {name}")
        for name, identity in proof["network"].items():
            if name in recheck()["network"]:
                self.docker("network", "rm", identity[0], label=f"Remoção de {name}")
        guard.run(recheck, "clean", plan["markers"])
        guard.run(recheck, "empty")
        fd = os.open(self.home, os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            for name in sorted(local, key=lambda n: (n == self.marker.name, n)):
                recheck()
                info = os.fstat(fd)
                current = self.home.stat()
                require(
                    (info.st_dev, info.st_ino) == (current.st_dev, current.st_ino),
                    "Diretório de estado substituído.",
                )
                path = self.home / name
                if name in self.local_snapshot():
                    entry = os.stat(name, dir_fd=fd, follow_symlinks=False)
                    require(
                        stat.S_ISREG(entry.st_mode)
                        and [entry.st_dev, entry.st_ino, digest(path)] == local[name],
                        f"Arquivo alterado: {name}.",
                    )
                    os.unlink(name, dir_fd=fd)
                    os.fsync(fd)
            remaining = recheck()
            require(
                not (
                    remaining["container"]
                    or remaining["network"]
                    or self.local_snapshot()
                ),
                "Os recursos ainda não foram completamente limpos.",
            )
            receipt = {"project": self.project, "volumes": proof["volume"]}
            if self.reuse.exists():
                local_file(self.reuse)
                previous = json.loads(self.reuse.read_text())
                has_birth = "volume_birth" in previous
                previous_birth = previous.pop("volume_birth", None)
                require(
                    previous == receipt
                    and (
                        not has_birth
                        or matches_volume_generation(previous_birth, birth)
                    ),
                    "Recibo de reset divergente.",
                )
                if not has_birth:
                    atomic_json(
                        self.reuse, receipt | {"volume_birth": volume_generation(birth)}
                    )
            else:
                atomic_json(
                    self.reuse, receipt | {"volume_birth": volume_generation(birth)}
                )
            guard.remove()
            recheck()
            info = os.stat(self.plan.name, dir_fd=fd, follow_symlinks=False)
            require(
                (info.st_dev, info.st_ino) == plan_identity[:2],
                "Plano de reset substituído.",
            )
            os.unlink(self.plan.name, dir_fd=fd)
            os.fsync(fd)
        finally:
            os.close(fd)

    def reset_guard(self, plan):
        return VolumeGuard(
            self,
            plan["guard"],
            plan["image"],
            plan["resources"]["volume"],
            writable=True,
        )

    def operate(self, command):
        self.preflight()
        safe_path(self.lock_path)
        self.lock_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        lock_fd = os.open(
            self.lock_path, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600
        )
        with os.fdopen(lock_fd, "w") as lock:
            self.lock_fd = lock.fileno()
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise Failure(f"Outro comando está operando {self.project}.") from None
            require(not self.plan.is_symlink(), "Plano de reset inseguro.")
            continuing = self.plan.exists()
            require(
                not continuing or command in ("reset", "status"),
                "Reset incompleto. Consulte status ou execute reset para retomar os mesmos recursos.",
            )
            self.load_local(resetting=continuing)
            if self.identity and self.identity.get("upgrade"):
                if command == "status":
                    plan = self.identity["upgrade"]
                    print("Upgrade incompleto: " + plan["phase"])
                    print("Origem " + plan["source"]["content"])
                    print("Destino vinculado ao plano " + plan["target"]["content"])
                    return 1
                require(
                    (command == "up" and self.upgrade_requested)
                    or command == "cancel-upgrade",
                    "Upgrade incompleto. Retome com up --upgrade ou avalie cancel-upgrade antes da migration.",
                )
            if command == "up" and self.legacy and not self.upgrade_requested:
                raise Failure(
                    "Instalação E2 sem versão vinculada; upgrade explícito exigido."
                )
            self.clear_temporary_guard()
            require(not self.reuse.is_symlink(), "Recibo de reset inseguro.")
            require(
                not self.restore_plan.is_symlink(), "Plano de restauração inseguro."
            )
            if self.restore_plan.exists():
                require(
                    command == "restore",
                    "Restauração incompleta. Execute restore com o mesmo backup.",
                )
                guard = demo_backup.restore_guard(self, demo_backup.load_plan(self))
                guard.find()
                self.guard_id = guard.identifier
            if continuing:
                self.plan_proof()
                plan = json.loads(self.plan.read_text())
                require(
                    plan["version"] == 2
                    and plan["project"] == self.project
                    and re.fullmatch("[0-9a-f]{24}", plan["guard"]),
                    "Plano de reset anterior ou incompatível. Preserve o inventário.",
                )
                guard = self.reset_guard(plan)
                guard.find()
                self.guard_id = guard.identifier
            try:
                inventory = self.inventory()
            except (Failure, GuardError) as error:
                if continuing:
                    raise Failure(
                        f"Reset incompleto. {error} Preserve o plano e consulte o runbook."
                    ) from None
                raise
            if continuing:
                detail = self.volume_difference(
                    plan["resources"]["volume"], inventory["volume"]
                )
                require(
                    not detail,
                    f"Reset incompleto, volumes {detail}. Preserve o plano e consulte o runbook.",
                )
                if "volume_birth" in plan:
                    require(
                        matches_volume_generation(
                            plan["volume_birth"], self.volume_birth(inventory["volume"])
                        ),
                        "Reset incompleto, geração física divergente. Preserve o plano.",
                    )
                if command == "status":
                    print(
                        "Reset incompleto. Retome com reset e confirmação literal somente se a identidade local permanecer a mesma. Se o dispositivo foi renumerado ou a identidade divergir, não repita o reset. Preserve plano, guarda e volumes e consulte o runbook."
                    )
                    return 1
            if command == "status":
                return 0 if self.status(inventory) else 1
            if command in ("backup", "restore"):
                getattr(demo_backup, command)(self, inventory)
                return 0
            if command == "up" and self.upgrade_requested:
                self.upgrade(inventory)
            elif command == "cancel-upgrade":
                self.cancel_upgrade(inventory)
            else:
                getattr(self, command)(inventory)
            return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upgrade", action="store_true")
    parser.add_argument("--instance", metavar="ID")
    parser.add_argument("--ports", type=int, nargs=2, metavar=("API", "WIDGET"))
    parser.add_argument("--backup-directory", type=Path, metavar="DIRETÓRIO")
    parser.add_argument(
        "command",
        choices=(
            "up",
            "status",
            "verify",
            "down",
            "reset",
            "backup",
            "restore",
            "cancel-upgrade",
        ),
    )
    args = parser.parse_args()
    if args.upgrade and args.command != "up":
        parser.error("--upgrade exige up.")
    if args.instance is not None and not re.fullmatch(r"[a-z0-9]{1,24}", args.instance):
        parser.error("--instance exige de 1 a 24 caracteres alfanuméricos minúsculos.")
    if (args.command in ("backup", "restore")) != (args.backup_directory is not None):
        parser.error("--backup-directory é obrigatório apenas para backup e restore.")
    try:
        return Demo(args).operate(args.command)
    except StateMismatch:
        prefix = "REPROVADA " if args.command == "verify" else ""
        print(prefix + MISMATCH, file=sys.stderr)
    except (
        Failure,
        GuardError,
        demo_backup.BackupError,
        demo_release.ReleaseError,
    ) as error:
        prefix = "REPROVADA " if args.command == "verify" else ""
        print(prefix + str(error), file=sys.stderr)
    except (OSError, ValueError, KeyError, TypeError):
        print(
            "Acesso ao Docker ou ao estado local falhou. Verifique permissões e integridade.",
            file=sys.stderr,
        )
    except KeyboardInterrupt:
        print(
            "Operação interrompida. Consulte status ou retome um reset iniciado.",
            file=sys.stderr,
        )
        return 130
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
