"""Run inside the networkless demo volume guard."""

import ctypes
import fcntl
import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import tarfile
from contextlib import ExitStack
from pathlib import Path, PurePosixPath

MARKER = ".clarus-installation"
TAR = (
    "tar",
    "--sort=name",
    "--format=gnu",
    "--numeric-owner",
    "--one-file-system",
)


def open_mounts(proofs, stack):
    mounts = {
        line.split()[4]
        for line in Path("/proc/self/mountinfo").read_text().splitlines()
    }
    result = {}
    for key, expected in proofs.items():
        root = f"/vol/{key}"
        if root not in mounts or any(path.startswith(root + "/") for path in mounts):
            raise ValueError("Montagem ausente ou aninhada.")
        fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        stack.callback(os.close, fd)
        info = os.fstat(fd)
        if [info.st_dev, info.st_ino] != expected:
            raise ValueError("Identidade da montagem divergente.")
        fcntl.flock(fd, fcntl.LOCK_EX)
        result[key] = fd
    return result


def read_marker(fd):
    try:
        entry = os.open(MARKER, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
    except FileNotFoundError:
        return None
    with os.fdopen(entry, "rb") as file:
        info = os.fstat(file.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("Marcador inseguro.")
        return file.read(65).decode("ascii")


def check_marker(fd, marker, action):
    if action == "mark":
        # The staging name belongs to the marker protocol. Unlinking it
        # also recovers an interruption between linking and unlinking.
        try:
            os.unlink(MARKER + ".new", dir_fd=fd)
        except FileNotFoundError:
            pass
    current = read_marker(fd)
    if current == marker:
        return
    if current is None and action == "mark":
        stage = MARKER + ".new"
        try:
            os.unlink(stage, dir_fd=fd)
        except FileNotFoundError:
            pass
        entry = os.open(
            stage,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
            0o444,
            dir_fd=fd,
        )
        with os.fdopen(entry, "wb") as file:
            file.write(marker.encode("ascii"))
            file.flush()
            os.fsync(file.fileno())
        os.link(stage, MARKER, src_dir_fd=fd, dst_dir_fd=fd)
        os.unlink(stage, dir_fd=fd)
        os.fsync(fd)
    elif current is not None or action != "clean" or os.listdir(fd):
        raise ValueError("Marcador da instalação divergente.")


def clean(fd):
    for name in os.listdir(fd):
        if name == MARKER:
            continue
        if stat.S_ISDIR(os.stat(name, dir_fd=fd, follow_symlinks=False).st_mode):
            if not shutil.rmtree.avoids_symlink_attacks:
                raise ValueError("Limpeza por descritor indisponível.")
            shutil.rmtree(name, dir_fd=fd)
        else:
            os.unlink(name, dir_fd=fd)
    # Persist the data removal before removing the authorization marker.
    os.fsync(fd)
    try:
        os.unlink(MARKER, dir_fd=fd)
    except FileNotFoundError:
        pass
    os.fchown(fd, 0, 0)
    os.fchmod(fd, 0o755)
    os.fsync(fd)
    if os.listdir(fd):
        raise ValueError("Volume ainda contém dados.")


def archive_chunks(fd, exclude=None):
    options = [f"--exclude=./{exclude}"] if exclude else []
    with subprocess.Popen(
        [*TAR, *options, "-cf", "-", "-C", f"/proc/self/fd/{fd}", "."],
        pass_fds=(fd,),
        stdout=subprocess.PIPE,
    ) as tar:
        header = bytearray(tar.stdout.read(512))
        if header[:2] != b"./" or header[156:157] != b"5":
            raise ValueError("Cabeçalho raiz inesperado.")
        # Adding and removing the recovery staging directory changes the root
        # mtime. Preserve the metadata and timestamps of the entries it holds.
        header[136:148] = b"00000000000\0"
        header[148:156] = b"        "
        header[148:156] = f"{sum(header):06o}\0 ".encode()
        yield header
        yield from iter(lambda: tar.stdout.read(1024 * 1024), b"")
        if tar.wait():
            raise ValueError("Arquivo de volume incompleto.")


def validate_tar(source, expected):
    checksum = hashlib.sha256()
    with source.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            checksum.update(chunk)
    if checksum.hexdigest() != expected:
        raise ValueError("Arquivo de backup divergente.")
    with tarfile.open(source, "r:") as file:
        seen = set()
        for entry in file:
            path = PurePosixPath(entry.name)
            if (
                path.is_absolute()
                or ".." in path.parts
                or (path.parts and path.parts[0].startswith(".clarus-restore-"))
                or path in seen
                or not (entry.isdir() or entry.isreg())
            ):
                raise ValueError("Entrada não suportada no backup.")
            seen.add(path)


def rename_without_replace(source, name, target, destination):
    rename = ctypes.CDLL(None, use_errno=True).renameat2
    if rename(source, os.fsencode(name), target, os.fsencode(destination), 1):
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error))


def drain_archive():
    while sys.stdin.buffer.read(1024 * 1024):
        pass


def verify_staging(proof):
    if (
        not stat.S_ISDIR(proof.st_mode)
        or proof.st_uid != os.geteuid()
        or stat.S_IMODE(proof.st_mode) != 0o700
        or not shutil.rmtree.avoids_symlink_attacks
    ):
        raise ValueError("Temporário de restauração inseguro.")


def finish_restore(fd, temporary, expected, *, retire_to=None):
    # An old interrupted cleanup is eligible only when the entire published
    # root, excluding the exact staging directory of this plan, is authenticated.
    checksum = hashlib.sha256()
    for chunk in archive_chunks(fd, exclude=temporary):
        checksum.update(chunk)
    if checksum.hexdigest() != expected:
        return False
    verify_staging(os.stat(temporary, dir_fd=fd, follow_symlinks=False))
    if retire_to is not None:
        rename_without_replace(fd, temporary, fd, retire_to)
        os.fsync(fd)
        temporary = retire_to
    shutil.rmtree(temporary, dir_fd=fd)
    os.fsync(fd)
    return True


def restore(fd, spec):
    name = ".clarus-restore-" + spec["token"]
    discard = name + ".cleanup"
    entries = set(os.listdir(fd))
    if discard in entries:
        drain_archive()
        if name in entries or not finish_restore(fd, discard, spec["digest"]):
            raise ValueError("Conteúdo publicado divergente durante a limpeza.")
        return
    if entries and name not in entries:
        raise ValueError("Volume contém dados.")
    try:
        os.mkdir(name, mode=0o700, dir_fd=fd)
        os.fsync(fd)
    except FileExistsError:
        pass
    stage_fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
    try:
        verify_staging(os.fstat(stage_fd))
        stage = Path(f"/proc/self/fd/{stage_fd}")
        tree = stage / "tree"
        source = stage / "volume.tar"
        ready = stage / "ready"
        try:
            marker = ready.lstat()
        except FileNotFoundError:
            marker = None
        if marker and (
            not stat.S_ISREG(marker.st_mode)
            or marker.st_nlink != 1
            or marker.st_uid != os.geteuid()
            or marker.st_size != 0
        ):
            raise ValueError("Marcador de publicação inseguro.")
        if entries - {name} and not (marker and tree.is_dir()):
            drain_archive()
            if not finish_restore(fd, name, spec["digest"], retire_to=discard):
                raise ValueError("Temporário legado e conteúdo publicado divergentes.")
            return
        if marker is None:
            if set(os.listdir(fd)) != {name}:
                raise ValueError("Dados antes da promoção.")
            if tree.exists():
                shutil.rmtree(tree)
            tree.mkdir()
            source.unlink(missing_ok=True)
            with source.open("xb") as file:
                shutil.copyfileobj(sys.stdin.buffer, file)
            validate_tar(source, spec["digest"])
            subprocess.run(
                [
                    "tar",
                    "--extract",
                    "--numeric-owner",
                    "--same-owner",
                    "--same-permissions",
                    "-f",
                    str(source),
                    "-C",
                    str(tree),
                ],
                pass_fds=(stage_fd,),
                check=True,
            )
            subprocess.run(["sync", "-f", str(tree)], pass_fds=(stage_fd,), check=True)
            with ready.open("xb") as file:
                os.fsync(file.fileno())
            os.fsync(stage_fd)
        else:
            # Docker streams an archive on every attempt. Drain it before
            # publishing anything to allow the caller to detect read errors.
            drain_archive()
        tree_fd = os.open(tree, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            info = os.fstat(tree_fd)
            for entry in os.listdir(tree_fd):
                rename_without_replace(tree_fd, entry, fd, entry)
            os.fchown(fd, info.st_uid, info.st_gid)
            os.fchmod(fd, stat.S_IMODE(info.st_mode))
            os.fsync(tree_fd)
            os.fsync(fd)
        finally:
            os.close(tree_fd)
        if not finish_restore(fd, name, spec["digest"], retire_to=discard):
            raise ValueError("Conteúdo publicado diverge do manifesto.")
    finally:
        os.close(stage_fd)


def main():
    action = sys.argv[1]
    spec = (
        json.loads(sys.argv[2])
        if action in ("archive", "restore", "contents")
        else json.load(sys.stdin)
    )
    with ExitStack() as stack:
        mounts = open_mounts(spec["mounts"], stack)
        if action == "archive":
            (fd,) = mounts.values()
            for chunk in archive_chunks(fd):
                sys.stdout.buffer.write(chunk)
            return
        if action == "restore":
            (fd,) = mounts.values()
            restore(fd, spec)
            return
        if action == "contents":
            (fd,) = mounts.values()
            entries = os.listdir(fd)
            if not entries:
                print("empty")
            elif entries and (
                set(entries)
                & {
                    ".clarus-restore-" + spec["token"],
                    ".clarus-restore-" + spec["token"] + ".cleanup",
                }
            ):
                print("staged")
            else:
                print("data")
            return
        if action == "pin":
            return
        if action == "prepare-media":
            os.fchown(mounts["media"], 10001, 10001)
            os.fsync(mounts["media"])
            return
        for key, fd in mounts.items():
            if action == "empty":
                if os.listdir(fd):
                    raise ValueError("Volume ainda contém dados.")
            else:
                check_marker(fd, spec["markers"][key], action)
        if action == "clean":
            for fd in mounts.values():
                clean(fd)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError):
        sys.exit("Operação recusada pelo guarda de volumes.")
