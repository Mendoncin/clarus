"""Exercise real HTTP error responses without archiving bodies or credentials."""

import argparse
import base64
import html
import http.client
import json
import re
import subprocess
from pathlib import Path
from urllib.parse import quote, quote_plus, urlencode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--env-file", type=Path, required=True)
    args = parser.parse_args()
    if (
        not re.fullmatch(r"clarus-demo-test-[a-z0-9]+", args.project)
        or args.port == 18080
    ):
        parser.error("Use a disposable demo project and its dedicated port.")
    values = [line.split("=", 1)[1] for line in args.env_file.read_text().splitlines()]
    if not values or not all(value.startswith("e1fixture") for value in values):
        instance = args.project.removeprefix("clarus-demo-test-")
        state = Path.home() / ".local/state/clarus-demo-instances" / instance
        if args.env_file != state / "demo.env" or args.env_file.is_symlink():
            parser.error("Use the canonical E2 disposable credentials.")
        identity = json.loads((state / "identity.json").read_text())
        if identity["project"] != args.project or identity["ports"][0] != args.port:
            parser.error("The E2 identity and port do not match.")
    marker = "e1fixture-private:/+%&<>"
    variants = {
        form.encode()
        for value in [*values, marker]
        for form in (
            value,
            quote(value, safe=""),
            quote_plus(value),
            html.escape(value),
            base64.b64encode(value.encode()).decode(),
        )
    }

    def clean(data, case):
        assert not any(value in data for value in variants), f"Secret in {case}."

    def check(
        label, path, code, *, headers=None, method="GET", data=None, expected=None
    ):
        connection = http.client.HTTPConnection("127.0.0.1", args.port, timeout=10)
        try:
            connection.request(
                method, path, body=data, headers=headers or {"Host": "localhost"}
            )
            response = connection.getresponse()
            document = response.read()
            assert response.status == code, (label, response.status)
            clean(document, label)
            clean(repr(response.getheaders()).encode(), label)
            if expected:
                assert expected.encode() in document, label
            print(f"{label}: HTTP {code}, body and headers checked.")
        finally:
            connection.close()

    bad = f"127.0.0.1:{args.port}"
    check(
        "Invalid Host HTML",
        "/login/",
        400,
        headers={"Host": bad},
        expected="Requisição inválida",
    )
    check(
        "Invalid Host plain text",
        "/login/",
        400,
        headers={"Host": bad, "Accept": "text/plain"},
    )
    auth = {"Host": "localhost", "Authorization": "Token " + quote(marker, safe="")}
    for accept in ("text/html", "text/plain", "application/json"):
        check(
            f"Controlled internal error {accept}",
            "/__e1-test__/crash/",
            500,
            headers=auth | {"Accept": accept},
            expected="Falha técnica",
        )
    check("Controlled SuspiciousOperation", "/__e1-test__/invalid/", 400, headers=auth)
    check(
        "Controlled 404 with secret in the reason and URL",
        "/__e1-test__/missing/?" + urlencode({"token": marker}),
        404,
        headers=auth,
        expected="Página não encontrada",
    )
    check(
        "Missing route with secret in query",
        "/__e1-absent__/?" + urlencode({"token": marker}),
        404,
        expected="Página não encontrada",
    )
    check(
        "Invalid token JSON",
        "/api/documents/",
        401,
        headers=auth | {"Accept": "application/json"},
    )
    check(
        "Rejected CSRF origin",
        "/login/",
        403,
        method="POST",
        data="username=fixture",
        headers={
            "Host": "localhost",
            "Origin": "http://example.invalid/" + quote(marker, safe=""),
            "Content-Type": "application/x-www-form-urlencoded",
        },
        expected="verificação CSRF",
    )
    for service in ("api", "ingress", "host-page"):
        logs = subprocess.run(
            ["docker", "logs", f"{args.project}-{service}-1"],
            check=True,
            capture_output=True,
            timeout=15,
        )
        clean(logs.stdout + logs.stderr, f"raw logs for {service}")
    print(
        f"Checked {len(variants)} secret representations. Raw container logs checked."
    )


if __name__ == "__main__":
    main()
