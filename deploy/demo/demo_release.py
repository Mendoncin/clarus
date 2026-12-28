"""Content-addressed deployment artifacts independent of the mutable checkout."""

import hashlib
import json
import os
import re
import stat
import subprocess
import tempfile
from pathlib import Path

from demo_identity import atomic_json, sync_directory

E2 = "be029789582fcaaacf3041d5f0822e55b63ac3e7"
INPUTS = (
    ".dockerignore",
    "Dockerfile",
    "requirements.lock",
    "compose.demo.yaml",
    "backend/apps",
    "backend/config",
    "backend/manage.py",
    "deploy/demo",
    "deploy/postgres",
    "deploy/static_build.py",
    "deploy/gunicorn.conf.py",
    "deploy/bk024-p4/reconcile_periodic.py",
    "deploy/bk024-p4/worker_supervisor.py",
)


class ReleaseError(Exception):
    pass


def require(condition, message):
    if not condition:
        raise ReleaseError(message)


def checksum(data):
    return hashlib.sha256(data).hexdigest()


def content_id(files):
    return checksum(json.dumps(files, sort_keys=True, separators=(",", ":")).encode())


def git(root, *args):
    return subprocess.check_output(["git", *args], cwd=root)


def file_inventory(directory):
    files = {}
    for path in sorted(directory.rglob("*")):
        require(not path.is_symlink(), "Symlink em artefato de versão.")
        if path.is_dir():
            continue
        require(path.is_file(), "Entrada de versão não regular.")
        files[path.relative_to(directory).as_posix()] = {
            "sha256": checksum(path.read_bytes()),
            "executable": bool(path.stat().st_mode & stat.S_IXUSR),
        }
    return files


def snapshot(root, base, *, disposable, revision=None):
    """Capture the actual build and operational inputs before using any of them."""
    require(base == base.resolve(), "Diretório de versões não canônico.")
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    head = git(root, "rev-parse", "HEAD").decode().strip()
    dirty = bool(git(root, "status", "--porcelain"))
    require(
        revision or disposable or not dirty,
        "Checkout alterado; versão aprovada exigida.",
    )
    revision = revision or (head if not disposable else None)
    if revision:
        names = git(root, "ls-tree", "-r", "--name-only", "-z", revision, "--", *INPUTS)
    else:
        names = git(
            root,
            "ls-files",
            "-z",
            "--cached",
            "--others",
            "--exclude-standard",
            "--",
            *INPUTS,
        )
    with tempfile.TemporaryDirectory(dir=base, prefix="capture-") as staging:
        tree = Path(staging) / "tree"
        tree.mkdir()
        for name in sorted(set(os.fsdecode(p) for p in names.split(b"\0") if p)):
            source = root / name
            target = tree / name
            if revision:
                mode = git(root, "ls-tree", revision, "--", name).split(b" ", 1)[0]
                require(mode in (b"100644", b"100755"), "Entrada Git não regular.")
                data = git(root, "show", f"{revision}:{name}")
                executable = mode == b"100755"
            else:
                if not source.exists() and not source.is_symlink():
                    continue
                require(
                    source == source.resolve() and source.is_file(),
                    "Entrada de build não regular.",
                )
                data = source.read_bytes()
                executable = bool(source.stat().st_mode & stat.S_IXUSR)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            target.chmod(0o755 if executable else 0o644)
        files = file_inventory(tree)
        identifier = content_id(files)
        result = {
            "content": identifier,
            "revision": revision or head,
            "candidate": not revision,
        }
        destination = base / identifier
        if not destination.exists():
            atomic_json(Path(staging) / "manifest.json", result | {"files": files})
            # Publish the manifest and tree together.
            for path in tree.rglob("*"):
                if path.is_file():
                    path.chmod(0o555 if path.stat().st_mode & stat.S_IXUSR else 0o444)
            for path in sorted(tree.rglob("*"), reverse=True):
                if path.is_dir():
                    path.chmod(0o555)
            tree.chmod(0o555)
            sync_directory(Path(staging))
            Path(staging).rename(destination)
            sync_directory(base)
        verify(base, result)
        return result


def verify(base, release):
    identifier = release["content"]
    require(
        re.fullmatch(r"[0-9a-f]{64}", identifier), "Identidade de conteúdo inválida."
    )
    directory = base / identifier
    require(directory == directory.resolve(), "Diretório de versão não canônico.")
    manifest_path = directory / "manifest.json"
    tree = directory / "tree"
    require(
        manifest_path == manifest_path.resolve() and tree == tree.resolve(),
        "Origem do manifesto ou árvore de versão divergente.",
    )
    manifest = json.loads(manifest_path.read_text())
    files = file_inventory(tree)
    require(
        not any(path.stat().st_mode & 0o222 for path in (tree, *tree.rglob("*"))),
        "Artefato de versão com permissão de escrita.",
    )
    require(
        files == manifest["files"]
        and content_id(files) == identifier
        and manifest["content"] == identifier
        and manifest["revision"] == release["revision"]
        and manifest["candidate"] == release["candidate"],
        "Artefatos da versão divergentes.",
    )
    return tree


def image_sources(tree):
    """Application files copied into /app, excluding generated bytecode/static."""
    files = {}
    for directory in ("apps", "config"):
        for path in (tree / "backend" / directory).rglob("*"):
            if path.is_file():
                relative = path.relative_to(tree / "backend").as_posix()
                # Match the build context allowlist in .dockerignore.
                if path.suffix == ".py" or (
                    directory == "apps"
                    and (
                        (path.suffix == ".html" and "templates" in path.parts)
                        or (path.suffix in (".css", ".js") and "static" in path.parts)
                        or relative
                        in (
                            "apps/conversations/evaluation_unicode/LICENSE.txt",
                            "apps/conversations/evaluation_unicode/confusables-15.1-pt.json",
                        )
                    )
                ):
                    files[relative] = checksum(path.read_bytes())
    for name, source in (
        ("manage.py", "backend/manage.py"),
        ("gunicorn.conf.py", "deploy/gunicorn.conf.py"),
    ):
        files[name] = checksum((tree / source).read_bytes())
    return files


def migration_inventory(tree):
    return {
        path.relative_to(tree).as_posix(): checksum(path.read_bytes())
        for path in (tree / "backend/apps").glob("*/migrations/*.py")
    }
