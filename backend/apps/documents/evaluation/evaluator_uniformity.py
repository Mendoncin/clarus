"""Local, synchronous E-F05 A1 controller; no report reader or E-F05 writer.

E-F04 still writes its own private reports. Their paths are discarded, never
opened. All run snapshots live outside the repo and are removed on exit.
"""

import os
import tempfile
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

from . import reevaluation
from .digests import sha256
from .uniformity import (
    DOMAIN_ERRORS,
    OPERATION_ERRORS,
    OperationEvidence,
    SourceBinding,
    assess_uniformity,
)


def _restrict_directory(path):
    """Restrict before any run bytes are written; failures abort the operation."""
    os.chmod(path, 0o700)
    if os.name != "nt":
        return
    # chmod on Windows does not set a DACL. Only owner, SYSTEM and local
    # administrators receive inheritable access; remove broader inherited ACEs.
    # ctypes is controller-only and never enters the identified scorer closure.
    import ctypes
    from ctypes import wintypes

    security = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    pointer = ctypes.c_void_p
    convert = security.ConvertStringSecurityDescriptorToSecurityDescriptorW
    convert.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        ctypes.POINTER(pointer),
        pointer,
    ]
    convert.restype = wintypes.BOOL
    get_dacl = security.GetSecurityDescriptorDacl
    get_dacl.argtypes = [
        pointer,
        ctypes.POINTER(wintypes.BOOL),
        ctypes.POINTER(pointer),
        ctypes.POINTER(wintypes.BOOL),
    ]
    get_dacl.restype = wintypes.BOOL
    set_dacl = security.SetNamedSecurityInfoW
    set_dacl.argtypes = [
        wintypes.LPWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        pointer,
        pointer,
        pointer,
        pointer,
    ]
    set_dacl.restype = wintypes.DWORD
    free = kernel.LocalFree
    free.argtypes, free.restype = [pointer], pointer
    descriptor, dacl = pointer(), pointer()
    present, defaulted = wintypes.BOOL(), wintypes.BOOL()
    sddl = "D:P(A;OICI;FA;;;OW)(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)"
    if not convert(sddl, 1, ctypes.byref(descriptor), None):
        raise OSError("snapshot ACL unavailable")
    try:
        if (
            not get_dacl(
                descriptor,
                ctypes.byref(present),
                ctypes.byref(dacl),
                ctypes.byref(defaulted),
            )
            or not present.value
            or not dacl.value
            or set_dacl(str(path), 1, 0x80000004, None, None, dacl, None)
        ):
            raise OSError("snapshot ACL unavailable")
    finally:
        free(descriptor)


def _read(path):
    # Preserve E-F04 bounded regular-file/symlink policy, including parents.
    return reevaluation._read(path, reevaluation.RUN_LIMIT)


def _error(binding, error):
    code = str(error)
    if code in OPERATION_ERRORS:
        return replace(binding, error=code)
    # Every other fixed E-F04 refusal is outside its admitted input contract.
    # Never propagate arbitrary exception text or private paths.
    if code in DOMAIN_ERRORS:
        return replace(binding, error=code, ineligible=True)
    return replace(binding, error="reevaluation_failed")


def verify_uniformity(baseline, candidate, *, artifacts, git_root, timeout=30):
    """Reevaluate every supplied path now, using one local controller context.

    No callback, report, host identifier, operation token or cached result can be
    supplied by callers. Artifact/producer checks remain exclusively E-F04's.
    All inputs are snapshotted before scoring, then rechecked through operation
    closure. This is controlled-host integrity, not hostile-host attestation.
    """
    if (
        not isinstance(baseline, (list, tuple))
        or not isinstance(candidate, (list, tuple))
        or any(not isinstance(p, (str, os.PathLike)) for p in (*baseline, *candidate))
        or isinstance(timeout, bool)
        or not isinstance(timeout, (int, float))
        or not 0 < timeout <= 300
    ):
        return assess_uniformity(None, None, (), operation=None)
    if not baseline or not candidate:
        return assess_uniformity(baseline, candidate, (), operation=None)
    token = sha256(uuid4().bytes)
    pid = os.getpid()
    operation = OperationEvidence(
        token, pid, len(baseline), len(candidate), False, tuple(reevaluation.PRODUCERS)
    )
    bindings, paths, snapshots = [], [], []
    results = {"baseline": [None] * len(baseline), "candidate": [None] * len(candidate)}
    try:
        with tempfile.TemporaryDirectory(prefix="clarus-ef05-inputs-") as temporary:
            root = Path(temporary)
            if root.resolve().is_relative_to(Path(__file__).resolve().parents[4]):
                raise OSError("unsafe temporary root")
            _restrict_directory(root)
            for role, sources in (("baseline", baseline), ("candidate", candidate)):
                for index, source in enumerate(sources):
                    b = SourceBinding(role, index, token, pid)
                    path = Path(source).absolute()
                    snapshot = root / f"{len(bindings)}.json"
                    paths.append(path)
                    snapshots.append(snapshot)
                    try:
                        data = _read(path)
                        b = replace(b, original_sha256=sha256(data))
                        fd = os.open(
                            snapshot, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600
                        )
                        with os.fdopen(fd, "wb") as stream:
                            stream.write(data)
                        run, digest = reevaluation.read_run(snapshot)
                        b = replace(
                            b,
                            delivered_sha256=digest,
                            run_id=run["run_id"],
                            selected=tuple(
                                (r["case_id"], r["case_digest"]) for r in run["cases"]
                            ),
                            commit=run["code"].get("commit", "")
                            if isinstance(run["code"], dict)
                            else "",
                            source_status=run["status"],
                            source_completeness=run["completeness"],
                        )
                    except reevaluation.ReevaluationError as error:
                        b = _error(b, error)
                    except (OSError, TypeError, ValueError):
                        b = replace(b, error="snapshot_failed")
                    bindings.append(b)
            # All slots remain represented, even after an earlier failure.
            for i, b in enumerate(bindings):
                if b.error:
                    continue
                b = replace(b, invoked=True)
                try:
                    if sha256(_read(snapshots[i])) != b.original_sha256:
                        raise reevaluation.ReevaluationError("source_run_changed")
                    report, _private_path = reevaluation.reevaluate(
                        snapshots[i],
                        artifacts=artifacts,
                        git_root=git_root,
                        timeout=timeout,
                    )
                    results[b.role][b.index] = report
                    if isinstance(report, dict) and isinstance(
                        report.get("source"), dict
                    ):
                        b = replace(
                            b,
                            returned_sha256=report["source"].get("sha256", ""),
                            returned_run_id=report["source"].get("run_id", ""),
                        )
                except reevaluation.ReevaluationError as error:
                    b = _error(b, error)
                except (
                    OSError,
                    ValueError,
                    TypeError,
                    RuntimeError,
                    KeyError,
                    AttributeError,
                ):
                    b = replace(b, error="reevaluation_failed")
                bindings[i] = b
            # Check every original and snapshot after ALL calls, including runs
            # processed early. E-F04 itself also checks its input before return.
            for i, b in enumerate(bindings):
                if not b.original_sha256:
                    continue
                try:
                    b = replace(
                        b,
                        source_unchanged=sha256(_read(paths[i])) == b.original_sha256,
                        snapshot_unchanged=sha256(_read(snapshots[i]))
                        == b.delivered_sha256,
                    )
                except reevaluation.ReevaluationError:
                    b = replace(b, error="source_run_changed")
                bindings[i] = b
    except (OSError, ValueError, TypeError):
        # Even temp creation/cleanup failures cannot turn into partial success.
        while len(bindings) < len(baseline) + len(candidate):
            n = len(bindings)
            role, index = (
                ("baseline", n)
                if n < len(baseline)
                else ("candidate", n - len(baseline))
            )
            bindings.append(
                SourceBinding(role, index, token, pid, error="snapshot_failed")
            )
        bindings = [
            replace(b, error="snapshot_failed", ineligible=False) for b in bindings
        ]
    operation = replace(operation, closed=os.getpid() == pid)
    return assess_uniformity(
        results["baseline"], results["candidate"], bindings, operation=operation
    )
