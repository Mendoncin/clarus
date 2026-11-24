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
    operations = []
    phase = "protocol"
    prepared_pid = None

    def profile(frame, event, arg):
        # Module-entry evidence also sees importlib imports subsequently removed
        # from sys.modules. It is not a definitive E-F03 closed-world proof.
        if event == "call" and frame.f_code.co_name == "<module>":
            name = frame.f_globals.get("__name__", "")
            observed.add(name)
            executed[name] = frame.f_code.co_filename

    def audit(event, args):
        if event == "import":
            observed.add(args[0])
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
            filename = getattr(module, "__file__", None) or executed.get(name)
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
        reply = {"ok": True, "evaluation": answer, "runtime": evidence}
    output = encode(reply)
    if len(output) > OUTPUT_LIMIT:
        reply = {
            "ok": False,
            "error": {"kind": "protocol", "phase": phase, "code": "output_too_large"},
            "runtime": evidence,
        }
        output = encode(reply)
    sys.stdout.buffer.write(output)


if __name__ == "__main__":
    main()
