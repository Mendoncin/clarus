"""Pin local Docker volumes while acting on the verified mounts."""

import json
import os
from contextlib import ExitStack
from pathlib import Path

TOOL = Path(__file__).with_name("volume_tool.py")
GUARD_LABEL = "org.clarus.demo.volume-guard"


class GuardError(Exception):
    pass


def require(condition):
    if not condition:
        raise GuardError("Guarda de volumes ou identidade montada divergente.")


class VolumeGuard:
    def __init__(self, demo, token, image, volumes, *, writable):
        self.demo = demo
        self.name = f"{demo.project}-guard-{token}"
        self.token = token
        self.image = image
        self.volumes = volumes
        self.writable = writable
        self.caps = (
            ("DAC_OVERRIDE", "FOWNER", "CHOWN") if writable else ("DAC_OVERRIDE",)
        )
        self.mounts = {}
        self.identifier = None

    def find(self):
        ids = self.demo.docker(
            "ps",
            "-aq",
            "--no-trunc",
            "--filter",
            f"name=^/{self.name}$",
        ).splitlines()
        if not ids:
            return
        (identifier,) = ids
        (row,) = json.loads(self.demo.docker("container", "inspect", identifier))
        config = row["HostConfig"]
        require(
            row["Id"] == identifier
            and row["Name"] == "/" + self.name
            and row["Image"] == self.image
            and row["Config"]["Labels"].get(GUARD_LABEL) == self.token
            and row["Config"]["User"] == "0:0"
            and row["Path"] == "sleep"
            and row["Args"] == ["infinity"]
            and config["NetworkMode"] == "none"
            and config["ReadonlyRootfs"]
            and not config["Privileged"]
            and config["CapDrop"] == ["ALL"]
            and set(config["CapAdd"]) == {f"CAP_{cap}" for cap in self.caps}
            and config["SecurityOpt"] == ["no-new-privileges"]
            and not config["PortBindings"]
            and {
                (
                    m["Type"],
                    m.get("Name"),
                    m["Source"],
                    m["Destination"],
                    m["RW"],
                    m.get("Driver"),
                )
                for m in row["Mounts"]
            }
            == {
                (
                    "volume",
                    name,
                    str(self.demo.docker_root / "volumes" / name / "_data"),
                    f"/vol/{self.key(name)}",
                    self.writable,
                    "local",
                )
                for name in self.volumes
            }
        )
        self.identifier = identifier
        if row["State"]["Running"]:
            return True
        return False

    def key(self, volume):
        return volume.removeprefix(self.demo.project + "_")

    def run(self, verify, action, markers=None):
        """Validate both the Docker object and its mounted root before operating."""
        existing = self.find()
        self.demo.guard_id = self.identifier
        with ExitStack() as stack:
            for name, proof in self.volumes.items():
                key = self.key(name)
                path = self.demo.docker_root / "volumes" / name / "_data"
                try:
                    fd = os.open(path, os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW)
                except OSError:
                    raise GuardError(
                        f"Diretório do volume inacessível ao guarda: {name}."
                    ) from None
                stack.callback(os.close, fd)
                info = os.fstat(fd)
                require(info.st_ino == proof[1] and info.st_nlink > 0)
                self.mounts[key] = [info.st_dev, info.st_ino]
            verify()
            if existing is None:
                modes = []
                caps = []
                for cap in self.caps:
                    caps.extend(("--cap-add", cap))
                for name in self.volumes:
                    readonly = "" if self.writable else ",readonly"
                    modes.extend(
                        (
                            "--mount",
                            f"type=volume,src={name},dst=/vol/{self.key(name)},volume-nocopy{readonly}",
                        )
                    )
                identifier = self.demo.docker(
                    "create",
                    "--pull",
                    "never",
                    "--name",
                    self.name,
                    "--label",
                    f"{GUARD_LABEL}={self.token}",
                    "--network",
                    "none",
                    "--read-only",
                    "--user",
                    "0:0",
                    "--cap-drop",
                    "ALL",
                    *caps,
                    "--security-opt",
                    "no-new-privileges",
                    *modes,
                    "--entrypoint",
                    "sleep",
                    self.image,
                    "infinity",
                    label="Criação do guarda de volumes",
                )
                try:
                    require(self.find() is not None and self.identifier == identifier)
                except Exception:
                    # The create response identifies the exact container we own.
                    self.identifier = identifier
                    self.remove()
                    raise
                self.demo.guard_id = identifier
            try:
                verify()
                if not existing:
                    self.demo.docker(
                        "start", self.identifier, label="Inicialização do guarda"
                    )
                    verify()
            except Exception:
                self.remove()
                raise
            if action:
                self.demo.docker(
                    "exec",
                    "-i",
                    self.identifier,
                    "python",
                    "-c",
                    TOOL.read_text(),
                    action,
                    input=json.dumps({"mounts": self.mounts, "markers": markers}),
                    label="Validação ou operação no volume montado",
                    timeout=600,
                )

    def remove(self):
        if self.identifier:
            self.demo.docker("rm", "-f", self.identifier, label="Liberação do guarda")
            self.demo.guard_id = None
            self.identifier = None
