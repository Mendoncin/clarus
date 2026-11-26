"""Read-only Git corroboration for the private isolated-scorer identity.

Only the controller calls Git. No subprocess is needed inside the scorer.
No dependency on the historical in-Django identity implementation.
"""

import hashlib
import os
import re
import subprocess
from pathlib import Path

PACKAGE = "backend/apps/documents/evaluation/"
LOCAL_FILES = tuple(
    sorted(
        [
            "backend/apps/__init__.py",
            "backend/apps/documents/__init__.py",
            "backend/apps/documents/chunking.py",
            *[
                PACKAGE + name + ".py"
                for name in (
                    "__init__",
                    "answerability",
                    "contracts",
                    "digests",
                    "extraction",
                    "grounding",
                    "metrics",
                    "schema",
                    "sources",
                    "spans",
                    "validation",
                    "scoring",
                    "scoring_client",
                    "scoring_process",
                    "scoring_protocol",
                    "scorer_identity",
                    "scorer_identity_source",
                )
            ],
        ]
    )
)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def location(root):
    return sha(os.path.normcase(str(Path(root).resolve())).encode("utf-8"))


def git_directory(root):
    root = Path(root).resolve()
    dot = root / ".git"
    if dot.is_dir():
        return dot
    text = dot.read_text(encoding="utf-8").strip()
    if not text.startswith("gitdir: "):
        raise ValueError("git_unavailable")
    text = text[8:]
    if os.name == "nt" and text.startswith("/mnt/"):
        text = text[5].upper() + ":/" + text[7:]
    admin = Path(text)
    if not admin.is_absolute():
        admin = root / admin
    # Retain the per-worktree HEAD/index. Git resolves commondir itself.
    return admin.resolve()


def git(root, *args, data=None):
    result = subprocess.run(
        [
            "git",
            "--no-optional-locks",
            "--git-dir",
            str(git_directory(root)),
            "--work-tree",
            str(Path(root).resolve()),
            *args,
        ],
        input=data,
        capture_output=True,
        timeout=10,
    )
    if result.returncode:
        raise ValueError("git_unavailable")
    return result.stdout


def blobs(root, commit, paths):
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("invalid_commit")
    git(root, "cat-file", "-e", commit + "^{commit}")
    queries = b"".join((commit + ":" + p + "\n").encode("utf-8") for p in paths)
    output = git(root, "cat-file", "--batch", data=queries)
    answer = {}
    offset = 0
    for path in paths:
        stop = output.index(b"\n", offset)
        header = output[offset:stop].split()
        offset = stop + 1
        if header[-1] == b"missing":
            answer[path] = None
            continue
        if len(header) != 3 or header[1] != b"blob":
            raise ValueError("invalid_git_object")
        size = int(header[2])
        answer[path] = output[offset : offset + size]
        offset += size + 1
    return answer


def checkout_policy(root):
    """Only prove the small EOL transformation we actually support."""
    root = Path(root)
    try:
        autocrlf = git(root, "config", "--get", "core.autocrlf").strip() == b"true"
    except ValueError:
        autocrlf = False
    try:
        global_attributes = git(root, "config", "--get", "core.attributesfile").strip()
    except ValueError:
        global_attributes = b""
    info = git_directory(root) / "info/attributes"
    safe = not global_attributes and not (info.is_file() and info.read_bytes().strip())
    head = git(root, "rev-parse", "HEAD").decode().strip()
    parents = {".gitattributes"}
    for path in LOCAL_FILES:
        parents.update(
            (p / ".gitattributes").as_posix()
            for p in Path(path).parents
            if str(p) != "."
        )
    attributes = blobs(root, head, sorted(parents))
    for path, blob in attributes.items():
        actual = root / path
        if actual.exists() or blob is not None:
            if (
                blob is None
                or not actual.is_file()
                or actual.read_bytes().replace(b"\r\n", b"\n") != blob
            ):
                safe = False
    attrs = git(
        root,
        "check-attr",
        "--all",
        "-z",
        "--stdin",
        data="\n".join(LOCAL_FILES).encode(),
    )
    parts = attrs.split(b"\0")
    eols = {}
    text_modes = {}
    for i in range(0, len(parts) - 2, 3):
        path, key, value = parts[i : i + 3]
        if key in {b"filter", b"working-tree-encoding", b"ident"} and value not in {
            b"unset",
            b"unspecified",
        }:
            safe = False
        if key == b"text":
            text_modes[path.decode()] = value.decode()
        if key == b"eol":
            eols[path.decode()] = value.decode()
    return {"safe": safe, "autocrlf": autocrlf, "eols": eols, "text_modes": text_modes}


def canonical_source(raw, blob, path, policy):
    if raw == blob:
        return raw, "identity"
    if (
        blob is not None
        and b"\r" not in blob
        and b"\0" not in blob
        and raw == blob.replace(b"\n", b"\r\n")
        and policy["safe"]
        and policy.get("text_modes", {}).get(path) != "unset"
        and policy["eols"].get(path) != "lf"
        and (policy["autocrlf"] or policy["eols"].get(path) == "crlf")
    ):
        return blob, "crlf"
    return raw, "unproven"


def source_context(root, commit=None):
    root = Path(root).resolve()
    issues = []
    try:
        head = git(root, "rev-parse", "HEAD").decode().strip()
        commit = commit or head
        declared = blobs(root, commit, LOCAL_FILES)
        current = blobs(root, head, LOCAL_FILES)
        policy = checkout_policy(root)
        staged = git(
            root, "diff", "--cached", "--name-only", "HEAD", "--", *LOCAL_FILES
        )
        if staged.strip():
            issues.append("code_dirty")
    except (OSError, ValueError, subprocess.SubprocessError):
        commit = commit or ""
        declared = current = dict.fromkeys(LOCAL_FILES)
        policy = {"safe": False, "autocrlf": False, "eols": {}}
        issues.append("git_unavailable")
    components = []
    for path in LOCAL_FILES:
        actual = root / path
        if not actual.is_file() or not actual.resolve().is_relative_to(root):
            issues.append("source_missing")
            raw = b""
        else:
            try:
                raw = actual.read_bytes()
            except OSError:
                issues.append("source_unreadable")
                raw = b""
        canonical, transform = canonical_source(raw, current[path], path, policy)
        if current[path] is None:
            issues.append("code_untracked")
        elif canonical != current[path]:
            issues.append("code_dirty")
        components.append(
            {
                "path": path,
                "sha256": sha(canonical),
                "raw_sha256": sha(raw),
                "git_sha256": sha(declared[path])
                if declared[path] is not None
                else None,
                "checkout": transform,
            }
        )
    return {
        "commit": commit,
        "location": location(root),
        "components": components,
        "issues": sorted(set(issues)),
    }


def corroborate_git(components, context):
    """Independent guard: manifest/source coherence alone cannot prove Git origin."""
    expected = {c["path"]: c["git_sha256"] for c in context["components"]}
    return (
        ["git_source_mismatch"]
        if any(expected.get(c["path"]) != c["sha256"] for c in components)
        else []
    )
