"""Cold backups and explicit restoration for the local demonstration."""

import hashlib
import hmac
import json
import os
import secrets
import subprocess
import sys
import tempfile
from contextlib import nullcontext
from tarfile import TarError

from demo_identity import atomic_json, sync_directory, volume_generation
from volume_guard import TOOL, VolumeGuard
from volume_tool import validate_tar


class BackupError(Exception):
    pass


def require(condition, message):
    if not condition:
        raise BackupError(message)


def signature(demo, manifest):
    return hmac.digest(
        demo.values["DEMO_SECRET_KEY"].encode(),
        json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode(),
        "sha256",
    ).hex()


def identity_proof(demo):
    identity = demo.identity
    require(
        identity
        and identity["phase"] == "bound"
        and identity.get("seeded")
        and identity.get("volume_markers"),
        "Backup e restauração exigem uma instalação E2 concluída com marcadores de volume.",
    )
    demo.validate_model()
    demo.require_config(identity["config"])
    return {
        "version": 1,
        "project": demo.project,
        "installation": identity["installation"],
        "credentials": demo.credentials(),
        "database": identity["database"],
        "config": identity["config"],
        **({"release": identity["release"]} if identity.get("release") else {}),
    }


def cold_inventory(demo):
    inventory = demo.inventory()
    require(not demo.active_containers, "A demo precisa estar parada. Execute down.")
    return inventory


def location(demo):
    directory = demo.backup_directory
    require(
        directory == directory.resolve()
        and directory not in (demo.home, demo.root)
        and demo.home not in directory.parents
        and demo.root not in directory.parents,
        "Use um caminho absoluto e canônico fora do checkout e do diretório da instalação.",
    )
    return directory


def guard_command(guard, name, action, **options):
    key = guard.key(name)
    spec = {"mounts": {key: guard.mounts[key]}, **options}
    return [
        "docker",
        "--context",
        "rootless",
        "exec",
        "-i",
        guard.identifier,
        "python",
        "-c",
        TOOL.read_text(),
        action,
        json.dumps(spec),
    ]


def stream(guard, name, action, *, source=None, target=None, **options):
    demo = guard.demo
    command = guard_command(guard, name, action, **options)
    try:
        output_file = (
            tempfile.TemporaryFile()
            if action == "archive" and target is None
            else nullcontext(target)
        )
        with output_file as output:
            subprocess.run(
                command,
                stdin=source or subprocess.DEVNULL,
                stdout=output if action == "archive" else subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env=demo.environment,
                pass_fds=(demo.lock_fd,),
                timeout=600,
                check=True,
            )
            if action == "archive":
                checksum = hashlib.sha256()
                output.seek(0)
                for chunk in iter(lambda: output.read(1024 * 1024), b""):
                    checksum.update(chunk)
                return checksum.hexdigest()
    except (OSError, subprocess.SubprocessError):
        raise BackupError(
            f"Operação de backup ou restauração falhou: {name}."
        ) from None


def backup(demo, inventory, *, source_release=None):
    manifest = identity_proof(demo)
    if source_release:
        manifest["source_release"] = source_release
    require(cold_inventory(demo) == inventory, "Inventário mudou antes do backup.")
    directory = location(demo)
    require(not directory.exists(), "O diretório do backup precisa ser novo.")
    demo.reset_database(inventory)
    directory.mkdir(mode=0o700)
    volumes = inventory["volume"]
    birth = demo.volume_birth(volumes)

    def verify():
        require(cold_inventory(demo) == inventory, "Inventário mudou durante o backup.")
        require(
            demo.volume_birth(volumes) == birth,
            "Geração operacional dos volumes mudou durante o backup.",
        )

    with demo.temporary_guard(volumes, writable=False) as guard:
        guard.run(verify, "check", demo.volume_markers())
        hashes = {}
        for name in sorted(volumes):
            with (directory / f"{guard.key(name)}.tar").open("x+b") as file:
                hashes[name] = stream(guard, name, "archive", target=file)
                file.flush()
                os.fsync(file.fileno())
            try:
                validate_tar(directory / f"{guard.key(name)}.tar", hashes[name])
            except (OSError, ValueError, TarError):
                raise BackupError(f"Arquivo de backup não suportado: {name}.") from None
            verify()
        manifest["archives"] = hashes
        atomic_json(
            directory / "manifest.json",
            {"manifest": manifest, "mac": signature(demo, manifest)},
        )
    print(f"Backup autenticado concluído em {directory}.")


def verify_archives(demo, directory, *, proof):
    path = directory / "manifest.json"
    demo.check_local_file(path)
    document = json.loads(path.read_text())
    manifest = document["manifest"]
    require(
        hmac.compare_digest(signature(demo, manifest), document["mac"]),
        "Assinatura do manifesto de backup inválida.",
    )
    require(
        all(manifest.get(key) == value for key, value in proof.items())
        and set(manifest["archives"]) == set(demo.identity["volume"]),
        "Backup incompatível com esta instalação.",
    )
    for name, expected in manifest["archives"].items():
        archive = directory / (name.removeprefix(demo.project + "_") + ".tar")
        demo.check_local_file(archive)
        try:
            validate_tar(archive, expected)
        except (OSError, ValueError, TarError):
            raise BackupError(
                f"Integridade do arquivo de backup divergente: {archive.name}."
            ) from None
    return document["mac"], manifest["archives"]


def read_manifest(demo, directory):
    proof = identity_proof(demo)
    path = directory / "manifest.json"
    demo.check_local_file(path)
    manifest = json.loads(path.read_text())["manifest"]
    demo.require_config(manifest["config"])
    return verify_archives(
        demo, directory, proof=proof | {"config": manifest["config"]}
    )


def load_plan(demo):
    demo.check_local_file(demo.restore_plan)
    plan = json.loads(demo.restore_plan.read_text())
    require(
        plan["version"] == 1
        and plan["project"] == demo.project
        and plan["installation"] == demo.identity["installation"]
        and len(plan["token"]) == 24
        and all(c in "0123456789abcdef" for c in plan["token"]),
        "Plano de restauração incompatível.",
    )
    return plan


def restore_guard(demo, plan):
    return VolumeGuard(
        demo,
        plan["token"],
        plan["image"],
        plan["volumes"],
        writable=True,
    )


def confirm(demo, volumes, inventory):
    print(f"Restauração de {demo.project}. A demo permanecerá parada.")
    for name in sorted(volumes):
        print(f"  {name}: {'presente' if name in inventory['volume'] else 'ausente'}")
    expected = f"RESTORE {demo.project}"
    require(
        demo.disposable or sys.stdin.isatty(),
        "A demo principal exige terminal interativo.",
    )
    print(f"Digite {expected} para confirmar.", flush=True)
    require(
        sys.stdin.readline().removesuffix("\n") == expected, "Restauração cancelada."
    )


def prepare(demo, plan, archives):
    inventory = cold_inventory(demo)
    volumes = inventory["volume"]
    recorded = plan["volumes"]
    label = "org.clarus.demo.restore"
    require(
        all(volumes.get(name) == proof for name, proof in recorded.items()),
        "Um volume do plano de restauração foi substituído.",
    )
    for name in archives.keys() - recorded.keys():
        if name not in volumes:
            key = name.removeprefix(demo.project + "_")
            demo.docker(
                "volume",
                "create",
                "--label",
                f"com.docker.compose.project={demo.project}",
                "--label",
                f"com.docker.compose.volume={key}",
                "--label",
                f"{label}={plan['token']}",
                name,
                label="Criação de volume da restauração",
            )
            volumes = cold_inventory(demo)["volume"]
        require(
            volumes[name][-1].get(label) == plan["token"],
            f"Volume apareceu fora do plano da restauração: {name}.",
        )
        recorded[name] = volumes[name]
        atomic_json(demo.restore_plan, plan)
    return recorded


def pending_volumes(guard, archives, token, *, resuming):
    pending = []
    for name in guard.volumes:
        expected = archives[name]
        if stream(guard, name, "archive") == expected:
            continue
        state = guard.demo.run(
            guard_command(guard, name, "contents", token=token),
            "Inspeção do conteúdo montado",
        )
        require(
            state == "empty" or (resuming and state == "staged"),
            f"Dados existentes divergentes: {name}.",
        )
        pending.append((name, expected))
    return pending


def restore(demo, inventory):
    directory = location(demo)
    mac, archives = read_manifest(demo, directory)
    require(cold_inventory(demo) == inventory, "Inventário mudou antes da restauração.")
    if demo.restore_plan.exists():
        plan = load_plan(demo)
        require(plan["backup"] == mac, "Retome usando o mesmo backup autenticado.")
    else:
        plan = {
            "version": 1,
            "project": demo.project,
            "installation": demo.identity["installation"],
            "volumes": inventory["volume"],
            "token": secrets.token_hex(12),
            "image": demo.image_id(),
            "backup": mac,
        }
    confirm(demo, archives, inventory)
    require(cold_inventory(demo) == inventory, "Inventário mudou após a confirmação.")
    if not demo.restore_plan.exists():

        def verify_before_plan():
            require(
                cold_inventory(demo) == inventory,
                "Inventário mudou durante a inspeção.",
            )

        if plan["volumes"]:
            with demo.temporary_guard(plan["volumes"], writable=False) as preflight:
                preflight.run(verify_before_plan, None)
                pending_volumes(preflight, archives, plan["token"], resuming=False)
        atomic_json(demo.restore_plan, plan)
    volumes = prepare(demo, plan, archives)
    birth = demo.volume_birth(volumes)

    def verify():
        require(
            cold_inventory(demo)["volume"] == volumes,
            "Inventário mudou durante a restauração.",
        )
        require(
            demo.volume_birth(volumes) == birth,
            "Geração operacional dos volumes mudou durante a restauração.",
        )

    guard = restore_guard(demo, plan)
    try:
        guard.run(verify, None)
        for name, expected in pending_volumes(
            guard, archives, plan["token"], resuming=True
        ):
            verify()
            with (directory / (guard.key(name) + ".tar")).open("rb") as file:
                stream(
                    guard,
                    name,
                    "restore",
                    source=file,
                    token=plan["token"],
                    digest=expected,
                )
            require(
                stream(guard, name, "archive") == expected,
                f"Volume restaurado diverge do backup: {name}.",
            )
        guard.run(verify, "check", demo.volume_markers())
        demo.journal()
        demo.check_cluster()
        verify()
        demo.identity["volume"] = volumes
        demo.identity["volume_birth"] = volume_generation(birth)
        demo.save_identity()
    finally:
        guard.remove()
    demo.restore_plan.unlink()
    sync_directory(demo.home)
    print(
        "Restauração verificada com a demo parada. Execute up e verify para concluir a recuperação."
    )
