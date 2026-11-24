"""Bounded standalone E-F02 executor. Never imports/prepares/calculates metrics.

No caller in the operational runner or comparator. Failure has no fallback.
"""

import os
import subprocess
import sys
import sysconfig
import tempfile
import threading
from pathlib import Path

from .scoring_protocol import (
    INPUT_LIMIT,
    OUTPUT_LIMIT,
    ProtocolError,
    decode,
    encode,
    validate_reply,
    validate_request,
)


class ScoringProcessError(RuntimeError):
    """Sanitized internal failure, deliberately without an evaluation attribute."""

    def __init__(self, code, *, phase="process", runtime=None):
        self.code = code
        self.phase = phase
        self.runtime = runtime
        super().__init__(code)


def _command(executable, cache):
    # Windows venv python.exe can be a redirector spawning another PID. Launch
    # the real interpreter so wait/kill/PID checks govern the scorer itself.
    if os.name == "nt" and Path(executable).resolve() == Path(sys.executable).resolve():
        executable = sys._base_executable
    return [
        str(executable),
        "-I",
        "-B",
        "-X",
        f"pycache_prefix={cache}",
        "-X",
        f"ef02_dependencies={sysconfig.get_path('purelib')}",
        str(Path(__file__).with_name("scoring_process.py").resolve()),
    ]


def _environment(temporary):
    # Keep only OS loader essentials. No ambient settings, credentials, PATH,
    # PYTHONPATH, home configuration or institutional variables enter the child.
    environment = {
        k: v for k, v in os.environ.items() if k.upper() in {"SYSTEMROOT", "WINDIR"}
    }
    environment.update(TEMP=temporary, TMP=temporary, TMPDIR=temporary)
    return environment


def _exchange(command, data, *, timeout, output_limit, temporary):
    try:
        process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=temporary,
            env=_environment(temporary),
        )
    except (OSError, ValueError):
        raise ScoringProcessError("start_failed") from None
    buffers = {"stdout": bytearray(), "stderr": bytearray()}
    overflow = threading.Event()

    def read(stream, name, limit):
        try:
            while chunk := stream.read1(8192):
                remaining = limit + 1 - len(buffers[name])
                buffers[name].extend(chunk[:remaining])
                if len(buffers[name]) > limit:
                    overflow.set()
                    process.kill()
                    return
        except (OSError, ValueError):
            return

    def write():
        try:
            process.stdin.write(data)
            process.stdin.close()
        except (BrokenPipeError, OSError, ValueError):
            return

    threads = [
        threading.Thread(
            target=read, args=(process.stdout, "stdout", output_limit), daemon=True
        ),
        threading.Thread(
            target=read, args=(process.stderr, "stderr", 65536), daemon=True
        ),
        threading.Thread(target=write, daemon=True),
    ]
    for thread in threads:
        thread.start()
    try:
        try:
            process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
            raise ScoringProcessError("timeout") from None
        for thread in threads:
            thread.join(timeout=2)
        if overflow.is_set():
            raise ScoringProcessError("output_too_large")
        if any(thread.is_alive() for thread in threads):
            raise ScoringProcessError("communication_failed")
        if process.returncode != 0:
            raise ScoringProcessError("nonzero_exit")
        return bytes(buffers["stdout"]), process.pid
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
        for stream in (process.stdin, process.stdout, process.stderr):
            stream.close()
        for thread in threads:
            thread.join(timeout=2)


def run_scoring(
    payload,
    *,
    timeout=30,
    input_limit=INPUT_LIMIT,
    output_limit=OUTPUT_LIMIT,
    python_executable=None,
):
    """Run one explicit case in a fresh interpreter, or raise a sanitized error.

    Local limits can only tighten the fixed wire limits. No alternative scoring
    path exists on startup, communication, timeout, protocol or scoring failure.
    """
    if (
        type(timeout) not in (int, float)
        or not 0 < timeout <= 300
        or type(input_limit) is not int
        or not 0 < input_limit <= INPUT_LIMIT
        or type(output_limit) is not int
        or not 0 < output_limit <= OUTPUT_LIMIT
    ):
        raise ScoringProcessError("invalid_limits")
    try:
        validate_request(payload)
        data = encode(payload)
    except ProtocolError:
        raise ScoringProcessError("invalid_request", phase="protocol") from None
    if len(data) > input_limit:
        raise ScoringProcessError("input_too_large", phase="protocol")
    with tempfile.TemporaryDirectory(prefix="clarus-ef02-") as temporary:
        output, pid = _exchange(
            _command(python_executable or sys.executable, Path(temporary) / "pycache"),
            data,
            timeout=timeout,
            output_limit=output_limit,
            temporary=temporary,
        )
    if not output:
        raise ScoringProcessError("empty_output")
    try:
        reply = decode(output)
        validate_reply(reply, pid)
        if pid == os.getpid():
            raise ProtocolError("same_process")
    except (ProtocolError, RecursionError):
        raise ScoringProcessError("invalid_output", phase="protocol") from None
    if not reply["ok"]:
        error = reply["error"]
        raise ScoringProcessError(
            error["code"], phase=error["phase"], runtime=reply["runtime"]
        )
    return reply
