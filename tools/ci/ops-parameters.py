"""Qualification of explicit SSM parameter names and isolated owner input."""

import io
import json
import sys
import tempfile
from pathlib import Path
from secrets import token_urlsafe
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "ops/secrets"))
from maintenance import receive, run_maintenance  # noqa: E402
from owner import fetch_owner  # noqa: E402
from read import NAMES, fetch  # noqa: E402


def refused(operation):
    try:
        operation()
    except ValueError:
        return
    raise AssertionError("unsafe secret input was accepted")


for environment in ("production", "staging"):
    client = Mock()
    names = [f"/clarus/{environment}/runtime/{name}" for name in NAMES]
    rows = [
        {"Name": name, "Value": token_urlsafe(40), "Type": "SecureString"}
        for name in names
    ]
    client.get_parameters.return_value = {"Parameters": rows}
    assert set(fetch(client, environment)) == set(NAMES)
    client.get_parameters.assert_called_with(Names=names, WithDecryption=True)
    for invalid in (
        rows[:-1],
        rows + [rows[0]],
        rows[:-1] + [rows[-1] | {"Type": "String"}],
        rows[:-1] + [rows[-1] | {"Value": rows[-2]["Value"]}],
    ):
        client.get_parameters.return_value = {"Parameters": invalid}
        refused(lambda: fetch(client, environment))
    owner = f"/clarus/{environment}/maintenance/owner"
    value = token_urlsafe(40)
    client.get_parameters.return_value = {
        "Parameters": [{"Name": owner, "Value": value, "Type": "SecureString"}]
    }
    payload = fetch_owner(client, environment)
    client.get_parameters.assert_called_with(Names=[owner], WithDecryption=True)
    assert receive(io.StringIO(json.dumps(payload)), environment) == value
    refused(lambda: receive(io.StringIO(json.dumps(payload)), "other"))
    other = "staging" if environment == "production" else "production"
    refused(lambda: receive(io.StringIO(json.dumps(payload)), other))
    client.get_parameters.return_value = {"Parameters": []}
    refused(lambda: fetch_owner(client, environment))
    refused(lambda: fetch_owner(client, "invalid"))

with tempfile.TemporaryDirectory() as directory:
    runtime = Path(directory) / "maintenance"
    for action in ("migrate", "grants", "verify_only"):
        password = token_urlsafe(40)
        service = "migrate" if action == "migrate" else "grants"

        def inspect(*args, **kwargs):
            command = args[0]
            assert command[-1] == service or action == "verify_only"
            assert password not in command
            assert command[:10] == [
                "docker",
                "compose",
                "-f",
                "/opt/clarus-ops/compose.yaml",
                "run",
                "--pull",
                "never",
                "--rm",
                "--no-deps",
                "-T",
            ]
            assert (runtime / f"{service}.env").is_file()
            assert len(list(runtime.iterdir())) == 1
            assert (runtime / f"{service}.env").stat().st_mode & 0o777 == 0o600
            env = dict(
                line.split("=", 1)
                for line in (runtime / f"{service}.env").read_text().splitlines()
            )
            assert env["PGSSLMODE"] == "verify-full"
            assert env.get("DB_USER", env.get("PGUSER")) == "clarus_owner"
            assert env.get("DB_PASSWORD", env.get("PGPASSWORD")) == password
            if action == "verify_only":
                assert "verify_only=1" in command

        with patch("maintenance.subprocess.run", side_effect=inspect):
            run_maintenance(action, password, "db.example", runtime)
        assert not runtime.exists()
        with patch(
            "maintenance.subprocess.run", side_effect=RuntimeError("synthetic failure")
        ):
            try:
                run_maintenance(action, password, "db.example", runtime)
            except RuntimeError:
                pass
            else:
                raise AssertionError("expected maintenance failure")
        assert not runtime.exists()

print("Private owner file lifecycle, explicit operation and cleanup verified")
print(
    "Explicit SSM scope, incomplete responses, wrong types, duplicate identities and cross-environment owner input verified"
)

if len(sys.argv) == 2:
    import os
    import subprocess

    image = sys.argv[1]
    reader = Path(__file__).resolve().parents[2] / "ops/secrets/read.py"
    with tempfile.TemporaryDirectory(
        dir=os.environ.get("XDG_RUNTIME_DIR", "/dev/shm")
    ) as directory:
        output = Path(directory) / "output"
        output.mkdir(mode=0o700)
        base = [
            "docker",
            "run",
            "--rm",
            "--network",
            "none",
            "-v",
            f"{output}:/output",
        ]
        subprocess.run(
            [*base, "--user", "0:0", image, "chown", "10001:10001", "/output"],
            check=True,
        )
        try:
            synthetic = """
import json, os, runpy, secrets
from pathlib import Path
from unittest.mock import Mock, patch
client = Mock()
names = ["/clarus/staging/runtime/" + k for k in ("django", "openai", "app", "producer", "worker", "throttle")]
client.get_parameters.return_value = {"Parameters": [
    {"Name": name, "Value": secrets.token_urlsafe(32), "Type": "SecureString"} for name in names
]}
with patch("boto3.client", return_value=client):
    runpy.run_path("/read.py", run_name="__main__")
client.get_parameters.assert_called_once_with(Names=names, WithDecryption=True)
target = Path("/output/parameters.json")
assert target.stat().st_uid == os.getuid() == 10001
assert target.stat().st_mode & 0o777 == 0o600
assert set(json.loads(target.read_bytes())) == {name.rsplit("/", 1)[1] for name in names}
print("Non-root SSM helper wrote private synthetic generation")
"""
            subprocess.run(
                [
                    *base,
                    "--read-only",
                    "--cap-drop",
                    "ALL",
                    "-e",
                    "CLARUS_ENV=staging",
                    "-v",
                    f"{reader}:/read.py:ro",
                    image,
                    "python",
                    "-c",
                    synthetic,
                ],
                check=True,
            )
        finally:
            subprocess.run(
                [
                    *base,
                    "--user",
                    "0:0",
                    image,
                    "python",
                    "-c",
                    "from pathlib import Path; import os; Path('/output/parameters.json').unlink(missing_ok=True); os.chown('/output',0,0)",
                ],
                check=True,
            )
            output.rmdir()
