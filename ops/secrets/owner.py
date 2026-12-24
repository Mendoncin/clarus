"""Operator-side SSM reader. Output must be a private pipe to maintenance.py."""

import json
import os
import stat
import sys


def fetch_owner(client, environment):
    if environment not in {"production", "staging"}:
        raise ValueError("invalid environment")
    name = f"/clarus/{environment}/maintenance/owner"
    response = client.get_parameters(Names=[name], WithDecryption=True)
    rows = response["Parameters"]
    if (
        response.get("InvalidParameters")
        or len(rows) != 1
        or rows[0]["Name"] != name
        or rows[0]["Type"] != "SecureString"
    ):
        raise ValueError("missing owner parameter")
    value = rows[0]["Value"]
    if not value.strip() or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ValueError("invalid owner parameter")
    return {"environment": environment, "owner": value}


if __name__ == "__main__":
    import boto3

    if not stat.S_ISFIFO(os.fstat(sys.stdout.fileno()).st_mode):
        raise SystemExit("private output pipe required")
    print(json.dumps(fetch_owner(boto3.client("ssm"), os.environ["CLARUS_ENV"])))
