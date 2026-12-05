"""External deadline acting only on a process tree created by this caller."""

import os
import signal
import subprocess


def watched_run(command, *, cwd, env, stdout, timeout):
    process = subprocess.Popen(
        command,
        cwd=cwd,
        env=env,
        stdout=stdout,
        stderr=subprocess.STDOUT,
        **(
            {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
            if os.name == "nt"
            else {"start_new_session": True}
        ),
    )
    proof = {
        "owned_root_pid": process.pid,
        "timeout_seconds": timeout,
        "timed_out": False,
        "tree_termination_attempted": False,
    }
    try:
        process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        proof["timed_out"] = True
        # poll uses our retained process handle: an exited/reused PID is never
        # targeted. No search by process name or host-wide termination exists.
        if process.poll() is None:
            proof["tree_termination_attempted"] = True
            if os.name == "nt":
                subprocess.run(
                    ["taskkill.exe", "/PID", str(process.pid), "/T", "/F"],
                    capture_output=True,
                    check=True,
                    timeout=20,
                )
            else:
                os.killpg(process.pid, signal.SIGKILL)
        process.wait(timeout=20)
    proof["owned_root_reaped"] = process.poll() is not None
    return (124 if proof["timed_out"] else process.returncode), proof
