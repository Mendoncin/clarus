"""Private H4 scorer identity; integrity in a controlled host, not attestation.

The manifest describes the finite scoring boundary. Runtime evidence is observed
independently, then reconciled with file origins, installed RECORDs and Git blobs.
The controller repeats source corroboration; a root digest alone proves none of it.
"""

import ast
import base64
import hashlib
import importlib.metadata as metadata
import importlib.util
import json
import os
import platform
import sys
import sysconfig
import types
import unicodedata
from functools import lru_cache
from pathlib import Path

from .scorer_identity_source import (
    LOCAL_FILES,
    corroborate_git,
    location,
    sha,
    source_context,
)

CONTRACT = "clarus.ai-evaluation.scorer-identity/1"
DISTRIBUTIONS = {"pypdf", "python-docx", "lxml", "typing-extensions", "packaging"}
DIRECT = {"pypdf", "python-docx", "packaging"}
NATIVE_GENERATED = {"cython_runtime", "_cython_3_2_9"}
# Code in another interpreter is invisible to this interpreter's observers.
SUBINTERPRETERS = {
    "_interpreters",
    "_interpchannels",
    "_interpqueues",
    "_xxsubinterpreters",
    "_xxinterpchannels",
}


def _source_members(filename):
    return code_members(
        compile(
            filename.read_bytes(),
            str(filename),
            "exec",
            dont_inherit=True,
            optimize=0,
        )
    )


def canonical(value):
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def digest(value):
    return sha(canonical(value))


def fingerprint(manifest, provenance):
    # Provenance is independently verified; the commit itself is not scorer code.
    return digest(manifest)


@lru_cache(maxsize=8192)
def code_digest(code):
    """Code identity without checkout filenames or marshal reference intern IDs."""

    def constant(value):
        if isinstance(value, types.CodeType):
            return {"code": code_digest(value)}
        if isinstance(value, tuple):
            return [constant(v) for v in value]
        if isinstance(value, frozenset):
            return sorted((constant(v) for v in value), key=repr)
        if isinstance(value, bytes):
            return {"bytes": value.hex()}
        return {"type": type(value).__name__, "repr": repr(value)}

    def shape(value):
        return {
            key: constant(getattr(value, key))
            for key in (
                "co_code",
                "co_consts",
                "co_names",
                "co_varnames",
                "co_freevars",
                "co_cellvars",
                "co_argcount",
                "co_posonlyargcount",
                "co_kwonlyargcount",
                "co_flags",
                "co_name",
                "co_qualname",
                "co_exceptiontable",
                "co_linetable",
            )
        }

    return digest(shape(code))


@lru_cache(maxsize=8192)
def code_members(code):
    result = {code_digest(code)}
    for item in code.co_consts:
        if isinstance(item, types.CodeType):
            result.update(code_members(item))
    return frozenset(result)


def environment():
    executable = Path(getattr(sys, "_base_executable", sys.executable)).resolve()
    binaries = {"interpreter": sha(executable.read_bytes())}
    # Windows' interpreter DLL contains the runtime, not just the launcher.
    dll = (
        Path(sys.base_prefix)
        / f"python{sys.version_info.major}{sys.version_info.minor}.dll"
    )
    if dll.is_file():
        binaries[dll.name] = sha(dll.read_bytes())
    return {
        "python_implementation": platform.python_implementation(),
        "python_version": sys.version,
        "cache_tag": sys.implementation.cache_tag,
        "unicode_version": unicodedata.unidata_version,
        "abi": sysconfig.get_config_var("SOABI"),
        "pointer_bits": 64 if sys.maxsize > 2**32 else 32,
        "runtime_binaries": binaries,
    }


def marker_environment():
    """PEP 508 values from interpreter facts only.

    packaging's default environment calls platform.uname(); on Windows a failed
    WMI query makes platform fall back to subprocesses, which the isolated child
    blocks as an operational violation. Markers needing host platform keys are
    therefore unverifiable here, never guessed.
    """
    info = sys.implementation.version
    version = f"{info.major}.{info.minor}.{info.micro}"
    if info.releaselevel != "final":
        version += info.releaselevel[0] + str(info.serial)
    return {
        "implementation_name": sys.implementation.name,
        "implementation_version": version,
        "os_name": os.name,
        "platform_python_implementation": platform.python_implementation(),
        "python_full_version": platform.python_version(),
        "python_version": ".".join(platform.python_version_tuple()[:2]),
        "sys_platform": sys.platform,
        "extra": "",
    }


def external_dependencies(dependencies):
    """Resolve distribution/module mapping and verify installed RECORD bytes.

    Required closure is checked with packaging's PEP 508 parser, including active
    transitive requirements. Optional extras not executed remain import attempts.
    No newly installed dependency, host subprocess or network request is involved.
    """
    try:
        # Marker.evaluate() always builds packaging's default environment; the
        # evaluator is applied directly to the explicit environment instead.
        from packaging.markers import _evaluate_markers
        from packaging.requirements import Requirement
        from packaging.utils import canonicalize_name
    except ImportError:
        return [], {}, ["dependency_unavailable"]

    issues, result, ownership = [], [], {}
    environment_values = marker_environment()
    for name in sorted(DISTRIBUTIONS):
        try:
            distribution = metadata.distribution(name)
            version = distribution.version
            if not version or not distribution.files:
                raise ValueError("unknown_distribution")
            files = []
            for relative in distribution.files:
                filename = distribution.locate_file(relative).resolve()
                # RECORD excludes its own digest; .pyc caches are never executed
                # by this client's fresh bytecode prefix. Every other file needs
                # installation evidence and actual bytes, not version alone.
                if relative.hash is None:
                    if str(relative).endswith((".pyc", ".dist-info/RECORD")):
                        continue
                    issues.append("dependency_file_unverified")
                    continue
                if not filename.is_relative_to(Path(dependencies).resolve()):
                    issues.append("dependency_origin_unverified")
                    continue
                data = filename.read_bytes()
                actual = hashlib.new(relative.hash.mode, data).digest()
                expected = base64.urlsafe_b64decode(
                    relative.hash.value + "=" * (-len(relative.hash.value) % 4)
                )
                if actual != expected:
                    issues.append("dependency_bytes_mismatch")
                logical = relative.as_posix()
                ownership[str(filename)] = name
                files.append({"path": logical, "sha256": sha(data)})
            required = []
            for expression in distribution.requires or []:
                requirement = Requirement(expression)
                if requirement.marker is not None:
                    try:
                        active = _evaluate_markers(
                            requirement.marker._markers, dict(environment_values)
                        )
                    except (KeyError, AttributeError, TypeError, ValueError):
                        # Includes UndefinedEnvironmentName (a KeyError subclass).
                        issues.append("dependency_marker_unverified")
                        continue
                    if not active:
                        continue
                target = canonicalize_name(requirement.name)
                required.append(target)
                if target not in DISTRIBUTIONS:
                    issues.append("dependency_unknown")
                elif metadata.version(target) not in requirement.specifier:
                    issues.append("dependency_incompatible")
            result.append(
                {
                    "name": name,
                    "version": version,
                    "role": "direct" if name in DIRECT else "transitive",
                    "requires": sorted(required),
                    "files": sorted(files, key=lambda f: f["path"]),
                }
            )
        except (OSError, ValueError, metadata.PackageNotFoundError):
            issues.append("dependency_unverified")
    return result, ownership, sorted(set(issues))


def structural_issues(root):
    """Finite local closure complements executed-path observations, never replaces them."""
    issues = []
    allowed = {
        p.removeprefix("backend/")
        .removesuffix(".py")
        .replace("/", ".")
        .removesuffix(".__init__")
        for p in LOCAL_FILES
    }
    for path in LOCAL_FILES:
        try:
            tree = ast.parse((Path(root) / path).read_bytes())
        except (OSError, SyntaxError):
            issues.append("source_unreadable")
            continue
        logical = path.removeprefix("backend/").removesuffix(".py").replace("/", ".")
        package = (
            logical.removesuffix(".__init__")
            if logical.endswith(".__init__")
            else logical.rpartition(".")[0]
        )
        for node in ast.walk(tree):
            modules = []
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                base = (
                    importlib.util.resolve_name(
                        "." * node.level + (node.module or ""), package
                    )
                    if node.level
                    else node.module
                )
                modules = [base] if base else []
                if base and base.startswith("apps"):
                    for alias in node.names:
                        candidate = base + "." + alias.name
                        relative = "backend/" + candidate.replace(".", "/")
                        if (
                            alias.name == "*"
                            or node.module is None
                            or (Path(root) / (relative + ".py")).is_file()
                            or (Path(root) / relative / "__init__.py").is_file()
                        ):
                            modules.append(candidate)
            elif isinstance(node, ast.Call) and (
                isinstance(node.func, ast.Name)
                and node.func.id == "__import__"
                or isinstance(node.func, ast.Attribute)
                and node.func.attr == "import_module"
            ):
                if (
                    not node.args
                    or not isinstance(node.args[0], ast.Constant)
                    or not isinstance(node.args[0].value, str)
                ):
                    issues.append("dynamic_import_unresolved")
                else:
                    target = node.args[0].value
                    if target.startswith("."):
                        try:
                            target = importlib.util.resolve_name(target, package)
                        except (ValueError, ImportError):
                            issues.append("dynamic_import_unresolved")
                    modules = [target]
            for module in modules:
                if module.startswith("apps.") and module not in allowed:
                    issues.append("local_dependency_undeclared")
    return sorted(set(issues))


def normalize_origin(filename, root, dependencies):
    if not filename or filename in {"built-in", "frozen"}:
        return filename or "namespace"
    if filename.startswith("<"):
        return "generated"
    path = Path(filename).resolve()
    for label, base in (
        ("local", Path(root)),
        ("dependency", Path(dependencies)),
        ("python", Path(sys.base_prefix)),
    ):
        if path.is_relative_to(base.resolve()):
            return label + "/" + path.relative_to(base.resolve()).as_posix()
    return "unknown/" + path.name


def classify(row, ownership):
    name, origin = row["name"], row["origin"]
    if origin.startswith("local/"):
        return "local" if origin[6:] in LOCAL_FILES else "unknown"
    if origin.startswith("dependency/"):
        return "external" if row.get("distribution") in DISTRIBUTIONS else "unknown"
    if origin == "native-generated" and name in NATIVE_GENERATED:
        return "native-generated"
    if origin == "generated" and row.get("generator") == "collections.namedtuple":
        return "stdlib-generated"
    if (
        os.name != "nt"
        and name == sysconfig._get_sysconfigdata_name()
        and origin
        == f"python/{sys.platlibdir}/python{sys.version_info.major}.{sys.version_info.minor}/{name}.py"
    ):
        return "stdlib"
    if origin in {"built-in", "frozen", "namespace"} or origin.startswith("python/"):
        if name.split(".")[0] in sys.stdlib_module_names or name in {
            "__main__",
            "builtins",
            "sys",
        }:
            return "stdlib"
    if not row["executed"] and not row["loaded"]:
        return "attempt-only"
    return "unknown"


def runtime_inventory(root, dependencies, observed, executed, generators, ownership):
    rows = []
    for name in sorted(set(sys.modules) | set(observed) | set(executed)):
        module = sys.modules.get(name)
        entry = executed.get(name, {})
        filename = getattr(module, "__file__", None) or entry.get("filename")
        spec = getattr(module, "__spec__", None)
        if not filename:
            filename = getattr(spec, "origin", None)
        origin = normalize_origin(filename, root, dependencies)
        if name in NATIVE_GENERATED and module is not None and not filename:
            origin = "native-generated"
        row = {
            "name": name,
            "origin": origin,
            "loaded": module is not None,
            "executed": bool(entry),
            "distribution": ownership.get(str(Path(filename).resolve()))
            if filename and not filename.startswith("<")
            else None,
            "generator": generators.get(name),
            "execution_origins": sorted(
                {
                    normalize_origin(f, root, dependencies)
                    for f in entry.get(
                        "filenames",
                        {entry["filename"]}
                        if entry.get("filename")
                        and not entry["filename"].startswith("<")
                        else set(),
                    )
                }
            ),
            "sha256": None,
            "generated_code": sorted(
                (
                    {"factory": factory, "sha256": code_digest(code)}
                    for code, factory in tuple(entry.get("generated", {}).items())
                ),
                key=lambda item: item["sha256"],
            ),
            "code_digests": sorted(
                code_digest(c) for c in tuple(entry.get("codes", []))
            ),
        }
        if (
            filename
            and not filename.startswith("<")
            and filename not in {"built-in", "frozen"}
        ):
            try:
                row["sha256"] = sha(Path(filename).read_bytes())
            except OSError:
                pass
        row["category"] = classify(row, ownership)
        rows.append(row)
    return rows


def verify_inventory(rows, components, root, dependencies, ownership):
    issues = []
    by_path = {c["path"]: c for c in components}
    for row in rows:
        category = classify(row, ownership)
        if any(origin != row["origin"] for origin in row.get("execution_origins", [])):
            issues.append("runtime_origin_inconsistent")
        if row["name"] in SUBINTERPRETERS:
            issues.append("runtime_execution_unobserved")
        if category != row["category"] or category == "unknown":
            issues.append("runtime_component_unknown")
        if row.get("generated_code") and not all(
            g["factory"] == "dataclasses"
            and any(
                r["name"] == "dataclasses" and r["category"] == "stdlib" and r["sha256"]
                for r in rows
            )
            for g in row["generated_code"]
        ):
            issues.append("runtime_generator_unverified")
        if category == "local":
            path = row["origin"][6:]
            logical = (
                path.removeprefix("backend/")
                .removesuffix(".py")
                .replace("/", ".")
                .removesuffix(".__init__")
            )
            if row["name"] != logical and not (
                row["name"] == "__main__" and path.endswith("/scoring_process.py")
            ):
                issues.append("runtime_origin_shadowed")
            if not row["executed"] or not row["code_digests"]:
                issues.append("runtime_execution_unverified")
            component = by_path.get(path)
            if component is None or row["sha256"] != component["raw_sha256"]:
                issues.append("runtime_source_mismatch")
            try:
                source = (Path(root) / path).read_bytes()
                members = code_members(
                    compile(
                        source,
                        str(Path(root) / path),
                        "exec",
                        dont_inherit=True,
                        optimize=0,
                    )
                )
                if not set(row["code_digests"]) <= members:
                    issues.append("runtime_code_mismatch")
            except (OSError, SyntaxError, ValueError):
                issues.append("runtime_source_unverified")
        elif category == "external":
            filename = (Path(dependencies) / row["origin"][11:]).resolve()
            if (
                ownership.get(str(filename)) != row["distribution"]
                or not filename.is_file()
                or sha(filename.read_bytes()) != row["sha256"]
            ):
                issues.append("runtime_dependency_mismatch")
            if filename.suffix == ".py":
                try:
                    members = code_members(
                        compile(
                            filename.read_bytes(),
                            str(filename),
                            "exec",
                            dont_inherit=True,
                            optimize=0,
                        )
                    )
                    if not set(row["code_digests"]) <= members:
                        issues.append("runtime_dependency_code_mismatch")
                except (OSError, SyntaxError, ValueError):
                    issues.append("runtime_dependency_unverified")
        elif category == "stdlib" and row["origin"].startswith("python/"):
            filename = Path(sys.base_prefix) / row["origin"][7:]
            if not filename.is_file() or sha(filename.read_bytes()) != row["sha256"]:
                issues.append("runtime_stdlib_mismatch")
            elif row["code_digests"]:
                # A stdlib name proves nothing about code executed under it.
                try:
                    if filename.suffix != ".py" or not set(
                        row["code_digests"]
                    ) <= _source_members(filename):
                        issues.append("runtime_stdlib_code_mismatch")
                except (OSError, SyntaxError, ValueError):
                    issues.append("runtime_stdlib_code_mismatch")
        elif category == "stdlib" and row["code_digests"]:
            # Built-in/frozen/namespace names have no source to bind code to.
            issues.append("runtime_stdlib_code_mismatch")
        elif category == "native-generated":
            if not any(
                r["name"] == "lxml.etree"
                and r["category"] == "external"
                and r["sha256"]
                for r in rows
            ):
                issues.append("native_generator_unverified")
    if not any(
        r["name"] == "apps.documents.evaluation.scoring" and r["executed"] for r in rows
    ):
        issues.append("scorer_execution_missing")
    if not any(
        r["name"] == "__main__" and r["origin"].endswith("/scoring_process.py")
        for r in rows
    ):
        issues.append("entrypoint_execution_missing")
    return sorted(set(issues))


EVIDENCE_FAILED = "identity_evidence_failed"


def _evidence(issues, step, *args, default):
    """Run an evidence step whose loss is representable without fabrication.

    Only steps that yield issues or an honestly empty listing are wrapped; an
    unexpected failure leaves identity UNVERIFIED and never touches scoring.
    Mandatory evidence (sources, environment, inventory) is never defaulted.
    """
    try:
        return step(*args)
    except Exception:
        issues.append(EVIDENCE_FAILED)
        return default


def build_identity(
    root,
    dependencies,
    context,
    insufficiency_answer,
    observed,
    executed,
    generators,
    observation_revision,
    unobserved=(),
):
    issues = []
    external, ownership, dependency_issues = _evidence(
        issues, external_dependencies, dependencies, default=([], {}, [])
    )
    issues.extend(dependency_issues)
    context = context or {
        "commit": "",
        "location": location(root),
        "components": [],
        "issues": ["git_unavailable"],
    }
    issues.extend(context["issues"])
    components = []
    expected = {c["path"]: c for c in context["components"]}
    for path in LOCAL_FILES:
        filename = Path(root) / path
        try:
            raw = filename.read_bytes()
            component = expected.get(path)
            if (
                component is None
                or component["raw_sha256"] != sha(raw)
                or not filename.resolve().is_relative_to(Path(root).resolve())
            ):
                issues.append("source_context_mismatch")
            components.append(
                {
                    "path": path,
                    "sha256": component["sha256"] if component else sha(raw),
                    "raw_sha256": sha(raw),
                }
            )
        except OSError:
            issues.append("source_missing")
            components.append(
                {"path": path, "sha256": sha(b""), "raw_sha256": sha(b"")}
            )
    issues.extend(_evidence(issues, corroborate_git, components, context, default=[]))
    issues.extend(_evidence(issues, structural_issues, root, default=[]))
    # Warm all verification dependencies before the final snapshot.
    env = environment()
    # Observe through verification. Repeated imports of an already observed
    # name must also invalidate a stale snapshot, even if removed afterwards.
    snapshot_revision = observation_revision[0]
    rows = runtime_inventory(
        root, dependencies, observed, executed, generators, ownership
    )
    issues.extend(
        _evidence(
            issues,
            verify_inventory,
            rows,
            components,
            root,
            dependencies,
            ownership,
            default=[],
        )
    )
    env["stdlib_components"] = [
        {"name": r["name"], "origin": r["origin"], "sha256": r["sha256"]}
        for r in rows
        if r["category"] == "stdlib"
    ]
    manifest = {
        "local_components": [
            {"path": c["path"], "sha256": c["sha256"]} for c in components
        ],
        "external_dependencies": external,
        "environment": env,
        "configuration": {"insufficiency_answer_sha256": digest(insufficiency_answer)},
    }
    identity_fingerprint = fingerprint(manifest, context)
    # These live observations can change during any evidence step above,
    # including fingerprint construction. Decide integrity only afterwards.
    if unobserved:
        issues.append("runtime_execution_unobserved")
    if observation_revision[0] != snapshot_revision:
        issues.append("module_inventory_changed")
    identity = {
        "contract": CONTRACT,
        "manifest": manifest,
        "runtime_inventory": rows,
        "provenance": {
            "commit": context["commit"],
            "location": context["location"],
            "components": components,
        },
        "integrity": {
            "status": "UNVERIFIED" if issues else "VERIFIED",
            "issues": sorted(set(issues)),
        },
        "fingerprint": identity_fingerprint,
    }
    identity["evidence_digest"] = digest(
        {k: v for k, v in identity.items() if k != "evidence_digest"}
    )
    return identity


def _shape(value, fields):
    if not isinstance(value, dict) or set(value) != set(fields):
        raise ValueError("partial_identity_structure")


def _hash(value):
    if (
        not isinstance(value, str)
        or len(value) != 64
        or any(c not in "0123456789abcdef" for c in value)
    ):
        raise ValueError("invalid_identity_hash")


def _text(value):
    if not isinstance(value, str) or not value:
        raise ValueError("invalid_identity_text")


def _list(value):
    if not isinstance(value, list):
        raise ValueError("invalid_identity_list")


def _relative(value):
    _text(value)
    if (
        value.startswith("/")
        or "\\" in value
        or ":" in value
        or any(p in {"", ".", ".."} for p in value.split("/"))
    ):
        raise ValueError("invalid_identity_path")


def validate_manifest(manifest):
    _shape(
        manifest,
        {"local_components", "external_dependencies", "environment", "configuration"},
    )
    _list(manifest["local_components"])
    for component in manifest["local_components"]:
        _shape(component, {"path", "sha256"})
        _relative(component["path"])
        _hash(component["sha256"])
    _list(manifest["external_dependencies"])
    names = set()
    for dependency in manifest["external_dependencies"]:
        _shape(dependency, {"name", "version", "role", "requires", "files"})
        _text(dependency["name"])
        _text(dependency["version"])
        if dependency["name"] in names or dependency["role"] not in {
            "direct",
            "transitive",
        }:
            raise ValueError("invalid_dependency_manifest")
        names.add(dependency["name"])
        _list(dependency["requires"])
        for name in dependency["requires"]:
            _text(name)
        _list(dependency["files"])
        for file in dependency["files"]:
            _shape(file, {"path", "sha256"})
            _relative(file["path"])
            _hash(file["sha256"])
    env = manifest["environment"]
    _shape(
        env,
        {
            "python_implementation",
            "python_version",
            "cache_tag",
            "unicode_version",
            "abi",
            "pointer_bits",
            "runtime_binaries",
            "stdlib_components",
        },
    )
    for field in ("python_implementation", "python_version", "unicode_version"):
        _text(env[field])
    for field in ("cache_tag", "abi"):
        if env[field] is not None:
            _text(env[field])
    if type(env["pointer_bits"]) is not int or env["pointer_bits"] not in {32, 64}:
        raise ValueError("invalid_runtime_architecture")
    if (
        not isinstance(env["runtime_binaries"], dict)
        or "interpreter" not in env["runtime_binaries"]
    ):
        raise ValueError("partial_runtime_binaries")
    for name, value in env["runtime_binaries"].items():
        _relative(name)
        _hash(value)
    _list(env["stdlib_components"])
    for component in env["stdlib_components"]:
        _shape(component, {"name", "origin", "sha256"})
        _text(component["name"])
        _relative(component["origin"])
        if component["sha256"] is not None:
            _hash(component["sha256"])
    _shape(manifest["configuration"], {"insufficiency_answer_sha256"})
    _hash(manifest["configuration"]["insufficiency_answer_sha256"])


def validate_identity(identity):
    """Wire integrity, distinct from independent source corroboration."""
    if not isinstance(identity, dict) or set(identity) != {
        "contract",
        "manifest",
        "runtime_inventory",
        "provenance",
        "integrity",
        "fingerprint",
        "evidence_digest",
    }:
        raise ValueError("invalid_identity")
    if (
        identity["contract"] != CONTRACT
        or identity["fingerprint"]
        != fingerprint(identity["manifest"], identity["provenance"])
        or identity["evidence_digest"]
        != digest({k: v for k, v in identity.items() if k != "evidence_digest"})
    ):
        raise ValueError("invalid_identity_digest")
    if set(identity["manifest"]) != {
        "local_components",
        "external_dependencies",
        "environment",
        "configuration",
    }:
        raise ValueError("partial_identity")
    validate_manifest(identity["manifest"])
    integrity = identity["integrity"]
    if (
        not isinstance(integrity, dict)
        or set(integrity) != {"status", "issues"}
        or not isinstance(integrity["issues"], list)
        or any(not isinstance(i, str) or not i for i in integrity["issues"])
    ):
        raise ValueError("invalid_integrity")
    if integrity["status"] not in {"VERIFIED", "UNVERIFIED"} or (
        integrity["status"] == "VERIFIED"
    ) != (integrity["issues"] == []):
        raise ValueError("contradictory_identity")
    provenance = identity["provenance"]
    if not isinstance(provenance, dict) or set(provenance) != {
        "commit",
        "location",
        "components",
    }:
        raise ValueError("partial_provenance")
    if not isinstance(provenance["commit"], str) or not isinstance(
        provenance["location"], str
    ):
        raise ValueError("invalid_provenance")
    if provenance["commit"] and (
        len(provenance["commit"]) != 40
        or any(c not in "0123456789abcdef" for c in provenance["commit"])
    ):
        raise ValueError("invalid_identity_commit")
    _hash(provenance["location"])
    _list(provenance["components"])
    for component in provenance["components"]:
        if not isinstance(component, dict) or set(component) != {
            "path",
            "sha256",
            "raw_sha256",
        }:
            raise ValueError("partial_component")
        _relative(component["path"])
        _hash(component["sha256"])
        _hash(component["raw_sha256"])
    if [component["path"] for component in provenance["components"]] != list(
        LOCAL_FILES
    ):
        raise ValueError("partial_provenance_components")
    _list(identity["runtime_inventory"])
    names = set()
    for row in identity["runtime_inventory"]:
        if not isinstance(row, dict) or set(row) != {
            "name",
            "origin",
            "loaded",
            "executed",
            "distribution",
            "generator",
            "execution_origins",
            "sha256",
            "code_digests",
            "generated_code",
            "category",
        }:
            raise ValueError("partial_runtime_component")
        if (
            not isinstance(row["name"], str)
            or row["name"] in names
            or not isinstance(row["origin"], str)
            or type(row["loaded"]) is not bool
            or type(row["executed"]) is not bool
        ):
            raise ValueError("invalid_runtime_component")
        _relative(row["origin"])
        names.add(row["name"])
        for field in ("distribution", "generator"):
            if row[field] is not None:
                _text(row[field])
        if row["sha256"] is not None:
            _hash(row["sha256"])
        _list(row["execution_origins"])
        for origin in row["execution_origins"]:
            _relative(origin)
        _list(row["generated_code"])
        for generated in row["generated_code"]:
            _shape(generated, {"factory", "sha256"})
            _text(generated["factory"])
            _hash(generated["sha256"])
        if row["category"] not in {
            "local",
            "external",
            "stdlib",
            "stdlib-generated",
            "native-generated",
            "attempt-only",
            "unknown",
        }:
            raise ValueError("invalid_runtime_category")
        if not isinstance(row["code_digests"], list) or any(
            not isinstance(v, str) or len(v) != 64 for v in row["code_digests"]
        ):
            raise ValueError("invalid_runtime_code")

    if [c["path"] for c in identity["manifest"]["local_components"]] != list(
        LOCAL_FILES
    ):
        raise ValueError("partial_manifest")
    if (
        not isinstance(identity["runtime_inventory"], list)
        or not identity["runtime_inventory"]
    ):
        raise ValueError("partial_inventory")


def verify_identity(identity, root, dependencies, *, declared_commit=None):
    validate_identity(identity)
    context = source_context(
        root, declared_commit or identity["provenance"]["commit"] or None
    )
    issues = list(context["issues"])
    if context["location"] != identity["provenance"]["location"]:
        issues.append("source_location_mismatch")
    components = identity["provenance"]["components"]
    if [{"path": c["path"], "sha256": c["sha256"]} for c in components] != identity[
        "manifest"
    ]["local_components"]:
        issues.append("manifest_source_mismatch")
    actual = {c["path"]: c for c in context["components"]}
    for component in components:
        if component["path"] not in actual or any(
            actual[component["path"]][key] != component[key]
            for key in ("sha256", "raw_sha256")
        ):
            issues.append("source_bytes_mismatch")
    issues.extend(corroborate_git(components, context))
    external, ownership, dependency_issues = external_dependencies(dependencies)
    issues.extend(dependency_issues)
    if external != identity["manifest"]["external_dependencies"]:
        issues.append("dependency_manifest_mismatch")
    expected_environment = environment()
    expected_environment["stdlib_components"] = [
        {"name": r["name"], "origin": r["origin"], "sha256": r["sha256"]}
        for r in sorted(identity["runtime_inventory"], key=lambda row: row["name"])
        if r["category"] == "stdlib"
    ]
    if expected_environment != identity["manifest"]["environment"]:
        issues.append("environment_mismatch")
    issues.extend(structural_issues(root))
    issues.extend(
        verify_inventory(
            identity["runtime_inventory"], components, root, dependencies, ownership
        )
    )
    return {
        "status": "UNVERIFIED" if issues else "VERIFIED",
        "issues": sorted(set(issues)),
    }
