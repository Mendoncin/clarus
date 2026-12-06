"""Fresh-interpreter E-F02 entrypoint; invoked only by the standalone client."""

import os
import sys
from pathlib import Path


def forbidden_module(name):
    roots = ("django", "openai", "psycopg", "psycopg2", "config", "celery")
    production = (
        "apps.documents.rag",
        "apps.documents.processing",
        "apps.documents.indexing",
        "apps.documents.embeddings",
        "apps.documents.tasks",
        "apps.assistants.generation",
    )
    evaluation = tuple(
        "apps.documents.evaluation." + part
        for part in (
            "runner",
            "corpus",
            "budget",
            "reporting",
            "comparison",
            "scoring_client",
        )
    )
    return any(
        name == p or name.startswith(p + ".") for p in roots + production + evaluation
    ) or (name.startswith("apps.") and (".models" in name or ".management" in name))


# Trust model: the profile and audit hook run inside the process they observe.
# They assume controlled execution and detect deviations of reviewed code; they
# are not independent attestation against hostile code that controls this same
# process (it can alter the observer state or act below Python). Guards here
# only keep such evidence from becoming VERIFIED; they are not a sandbox.
#
# Code can run outside the main-thread profile (threads), arrive as native code
# (ctypes) or be built from code objects without a module entry. None is used by
# the scorer; any occurrence leaves the inventory unproven (identity only).
UNOBSERVED_EXECUTION = frozenset(
    {
        "_thread.start_new_thread",
        "_thread.start_joinable_thread",
        "ctypes.dlopen",
        "function.__new__",
        "code.__new__",
    }
)


def replaces_code(event, args):
    """In-place swap of executable code (``function.__code__ = other``).

    The profile records the code that runs, not where a swapped code object came
    from, so its provenance is never corroborated. Conservative for any target:
    the scorer never assigns ``__code__``. Leaves identity UNVERIFIED only.
    """
    return (
        event == "object.__setattr__"
        and len(args) > 1
        and isinstance(args[1], str)
        and str.__eq__(args[1], "__code__") is True
    )


def main():
    backend = Path(__file__).resolve().parents[3]
    # Executor-controlled interpreter dependencies, never selected by the JSON
    # payload/PYTHONPATH. Needed when bypassing a Windows venv redirector.
    dependencies = Path(sys._xoptions["ef02_dependencies"]).resolve(strict=True)
    # -I excludes cwd/PYTHONPATH. Add exactly the known backend package root;
    # no request can select an import root, module name or callable.
    sys.path.insert(0, str(backend))
    sys.path.insert(1, str(dependencies))
    observed = set(sys.modules)
    executed = {}
    generators = {}
    observation_revision = [0]
    entrypoint_code = sys._getframe().f_code
    generated_codes = {}
    unobserved = set()
    executed["__main__"] = {"filename": __file__, "codes": {sys._getframe(1).f_code}}
    operations = []
    phase = "protocol"
    prepared_pid = None

    def profile(frame, event, arg):
        if event == "call":
            module_entry = frame.f_code.co_name == "<module>"
            if not module_entry and phase not in {"preparation", "scoring"}:
                return
            name = frame.f_globals.get("__name__", "")
            filename = frame.f_code.co_filename
            if module_entry:
                observation_revision[0] += 1
            if module_entry or name.startswith("apps."):
                observed.add(name)
                entry = executed.setdefault(
                    name, {"filename": filename, "codes": set()}
                )
                if not filename.startswith("<"):
                    entry.setdefault("filenames", set()).add(filename)
                if frame.f_code in generated_codes:
                    entry.setdefault("generated", {})[frame.f_code] = generated_codes[
                        frame.f_code
                    ]
                else:
                    entry["codes"].add(frame.f_code)
                if filename == "<string>" and frame.f_back is not None:
                    caller = frame.f_back
                    if (
                        caller.f_globals.get("__name__") == "collections"
                        and caller.f_code.co_name == "namedtuple"
                    ):
                        generators[name] = "collections.namedtuple"

    def audit(event, args):
        if event in {"sys.setprofile", "sys.settrace"}:
            caller = sys._getframe(1)
            entrypoint_cleanup = caller.f_code is entrypoint_code
            if not entrypoint_cleanup:
                operations.append(event)
                raise PermissionError("scoring_observer_override_forbidden")
        if (
            event in UNOBSERVED_EXECUTION
            or replaces_code(event, args)
            or (event == "exec" and getattr(args[0], "co_name", None) != "<module>")
        ):
            unobserved.add(event)
        if event == "exec" and args[0].co_filename == "<string>":
            caller = sys._getframe(1)
            factory = caller.f_globals.get("__name__")
            expected_factory = (
                Path(sys.base_prefix)
                / (
                    "Lib"
                    if os.name == "nt"
                    else f"{sys.platlibdir}/python{sys.version_info.major}.{sys.version_info.minor}"
                )
                / "dataclasses.py"
            )
            if (
                factory == "dataclasses"
                and Path(caller.f_code.co_filename).resolve()
                == expected_factory.resolve()
            ):

                def remember(code):
                    generated_codes[code] = "dataclasses"
                    for value in code.co_consts:
                        if isinstance(value, type(code)):
                            remember(value)

                remember(args[0])
        if event == "import":
            observation_revision[0] += 1
            observed.add(args[0])
            # Native imports have no Python module frame. The resolved audit
            # event still preserves the actual origin if sys.modules is pruned.
            if len(args) > 1 and isinstance(args[1], str) and args[1]:
                entry = executed.setdefault(
                    args[0], {"filename": args[1], "codes": set()}
                )
                entry.setdefault("filenames", set()).add(args[1])
        if event in {
            "socket.connect",
            "socket.bind",
            "socket.getaddrinfo",
            "socket.gethostbyname",
            "socket.gethostbyaddr",
            "socket.sendto",
            "sqlite3.connect",
            "subprocess.Popen",
            "os.system",
            "os.exec",
            "os.posix_spawn",
        }:
            operations.append(event)
            raise PermissionError("scoring_operational_access_forbidden")

    sys.setprofile(profile)
    sys.addaudithook(audit)
    from apps.documents.evaluation.scoring_protocol import (
        INPUT_LIMIT,
        OUTPUT_LIMIT,
        ProtocolError,
        decode,
        encode,
        validate_evaluation,
        validate_request,
    )

    def origin(filename):
        if not filename or filename in {"built-in", "frozen"}:
            return filename or "namespace"
        path = Path(filename).resolve()
        for label, root in (
            ("backend", backend),
            ("environment", dependencies),
            ("environment", Path(sys.prefix).resolve()),
            ("python", Path(sys.base_prefix).resolve()),
        ):
            if path.is_relative_to(root):
                return label + "/" + path.relative_to(root).as_posix()
        return "external/" + path.name

    def runtime():
        names = set(sys.modules) | observed
        modules = []
        for name in sorted(names):
            module = sys.modules.get(name)
            filename = getattr(module, "__file__", None) or executed.get(name, {}).get(
                "filename"
            )
            modules.append(
                {"name": name, "origin": origin(filename), "loaded": module is not None}
            )
        return {
            "pid": os.getpid(),
            "prepared_pid": prepared_pid,
            "phase": phase,
            "modules": modules,
            "import_events": sorted(observed),
            "forbidden_modules": sorted(n for n in names if forbidden_module(n)),
            "blocked_operations": operations,
            "isolated": sys.flags.isolated,
            "bytecode_writes_disabled": sys.dont_write_bytecode,
            "environment_keys": sorted(os.environ),
        }

    answer = None
    error = None
    try:
        data = sys.stdin.buffer.read(INPUT_LIMIT + 1)
        if len(data) > INPUT_LIMIT:
            raise ProtocolError("input_too_large")
        payload = decode(data)
        validate_request(payload)
        phase = "preparation"
        from apps.documents.evaluation.scoring import (
            prepare_from_artifacts,
            score_request,
        )

        prepared, prepared_pid = prepare_from_artifacts(
            payload["artifacts"], payload["case_id"]
        )
        phase = "scoring"
        answer = score_request(payload, prepared)
        validate_evaluation(answer)
        phase = "complete"
    except ProtocolError as exc:
        # All ProtocolError messages are fixed internal codes, never input values.
        error = {"kind": "protocol", "phase": phase, "code": str(exc)}
    except Exception as exc:
        from apps.documents.evaluation.contracts import EvaluationInputError

        error = {
            "kind": "input" if isinstance(exc, EvaluationInputError) else "internal",
            "phase": phase,
            "code": exc.issue.code
            if isinstance(exc, EvaluationInputError)
            else "scoring_failed",
        }
    identity = None
    if error is None:
        try:
            from apps.documents.evaluation.scorer_identity import build_identity

            identity = build_identity(
                backend.parent,
                dependencies,
                payload.get("identity_context"),
                payload["insufficiency_answer"],
                observed,
                executed,
                generators,
                observation_revision,
                unobserved,
            )
        except Exception:
            # Recoverable evidence failures are already UNVERIFIED inside
            # build_identity. Here mandatory evidence is missing, so the contract
            # admits no identity: a fixed, controlled error, never a fallback.
            identity = None
            error = {"kind": "internal", "phase": "identity", "code": "identity_failed"}
    sys.setprofile(None)
    evidence = runtime()
    if evidence["forbidden_modules"] or operations:
        error = {
            "kind": "isolation",
            "phase": phase,
            "code": "operational_boundary_violated",
        }
    if error is not None:
        reply = {"ok": False, "error": error, "runtime": evidence}
    else:
        reply = {
            "ok": True,
            "evaluation": answer,
            "runtime": evidence,
            "identity": identity,
        }
    output = encode(reply)
    if len(output) > OUTPUT_LIMIT:
        reply = {
            "ok": False,
            "error": {"kind": "protocol", "phase": phase, "code": "output_too_large"},
            "runtime": evidence,
        }
        output = encode(reply)
    # The audit hook remains active through identity sealing and serialization.
    # Discard already serialized success bytes if their positive identity is
    # now known to be stale. Do not rebuild/retry an identity in this final tail.
    # This is an in-process check before writing, not atomic attestation of I/O.
    if reply["ok"] and identity["integrity"]["status"] == "VERIFIED" and unobserved:
        reply = {
            "ok": False,
            "error": {
                "kind": "internal",
                "phase": "identity",
                "code": "identity_failed",
            },
            "runtime": evidence,
        }
        output = encode(reply)
    sys.stdout.buffer.write(output)


if __name__ == "__main__":
    main()
