"""Run existing Chrome fixtures on isolated F06 ports/databases, without providers.

Windows: venv/Scripts/python.exe backend/tests/f06_browsers.py [panel widget feedback]
Requires the dedicated test container used by f06_verify.py and Chrome + Node.
"""

import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LAUNCHER = ROOT / "backend/tests/f06_verify.py"
NODE = "node.exe" if os.name == "nt" else "node"
PORTS = {"8098": "19398", "8000": "19300", "8081": "19381", "8082": "19382"}


def isolated_source(source):
    for before, after in PORTS.items():
        source = source.replace(before, after)
    return source


def run_scenario(name, folder):
    kind = "panel" if name == "panel" else "widget"
    port = 19398 if kind == "panel" else 19300
    for candidate in [port] if kind == "panel" else [19300, 19381, 19382]:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", candidate))
    source = (ROOT / f"backend/tests/{kind}_browser_server.py").read_text(
        encoding="utf8"
    )
    source = source.replace(
        "str(Path(__file__).resolve().parents[1])", repr(str(ROOT / "backend"))
    )
    source = source.replace(
        f"test_clarus_{kind}_browser", f"test_clarus_f06_{kind}_browser"
    )
    server_path = folder / f"{name}-server.py"
    server_path.write_text(isolated_source(source), encoding="utf8")
    smoke = (ROOT / f"backend/tests/js/{name}-browser-smoke.mjs").read_text(
        encoding="utf8"
    )
    smoke_path = folder / f"{name}-smoke.mjs"
    smoke_path.write_text(isolated_source(smoke), encoding="utf8")
    ready, shutdown = (
        ("__panel_fixture__/", "__panel_shutdown__/")
        if kind == "panel"
        else ("__smoke__/stats/", "__smoke__/shutdown/")
    )
    with (folder / f"{name}.log").open("w", encoding="utf8") as log:
        server = subprocess.Popen(
            [
                sys.executable,
                str(LAUNCHER),
                "--database",
                "clarus_f06_browsers",
                str(server_path),
            ],
            cwd=ROOT,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            deadline = time.monotonic() + 300
            while time.monotonic() < deadline:
                if server.poll() is not None:
                    raise RuntimeError(f"{name}: fixture exited {server.returncode}")
                try:
                    with urllib.request.urlopen(
                        f"http://127.0.0.1:{port}/{ready}", timeout=2
                    ) as response:
                        if response.status == 200:
                            break
                except (OSError, urllib.error.URLError):
                    time.sleep(0.25)
            else:
                raise TimeoutError(f"{name}: fixture readiness")
            print(f"{name}: isolated fixture ready", flush=True)
            subprocess.run([NODE, str(smoke_path)], cwd=ROOT, check=True, timeout=300)
        finally:
            if server.poll() is None:
                try:
                    urllib.request.urlopen(
                        f"http://127.0.0.1:{port}/{shutdown}", timeout=5
                    ).close()
                except OSError:
                    pass
                try:
                    server.wait(timeout=60)
                except subprocess.TimeoutExpired:
                    server.terminate()
                    server.wait(timeout=30)
            if server.returncode:
                print(
                    (folder / f"{name}.log").read_text(encoding="utf8"), file=sys.stderr
                )
    if server.returncode:
        raise RuntimeError(f"{name}: teardown exit={server.returncode}")
    print(f"{name}: clean teardown exit=0", flush=True)


def main():
    names = sys.argv[1:] or ["panel", "widget", "feedback"]
    if set(names) - {"panel", "widget", "feedback"}:
        raise SystemExit("Choose panel, widget, feedback (or all by default)")
    subprocess.run(
        [sys.executable, str(LAUNCHER), "--database", "clarus_f06_browsers", "--setup"],
        cwd=ROOT,
        check=True,
    )
    with tempfile.TemporaryDirectory(prefix="clarus-f06-browser-") as folder:
        for name in names:
            run_scenario(name, Path(folder))


if __name__ == "__main__":
    main()
