"""Fetch only the configured environment's enumerated SecureStrings."""

import json
import os
from pathlib import Path

NAMES = ("django", "openai", "app", "producer", "worker", "throttle")


def fetch(client, environment):
    if environment not in {"staging", "production"}:
        raise ValueError("invalid environment")
    prefix = f"/clarus/{environment}/runtime/"
    names = [prefix + name for name in NAMES]
    response = client.get_parameters(Names=names, WithDecryption=True)
    rows = response["Parameters"]
    values = {
        row["Name"]: row["Value"] for row in rows if row["Type"] == "SecureString"
    }
    if (
        response.get("InvalidParameters")
        or len(rows) != len(names)
        or set(values) != set(names)
    ):
        raise ValueError("incomplete SSM response")
    if any(
        not v.strip() or any(ord(c) < 32 or ord(c) == 127 for c in v)
        for v in values.values()
    ):
        raise ValueError("invalid parameter value")
    result = {name: values[prefix + name] for name in NAMES}
    if len({result[name] for name in ("producer", "worker", "throttle")}) != 3:
        raise ValueError("Valkey identities require distinct credentials")
    return result


if __name__ == "__main__":
    import boto3

    os.umask(0o077)
    values = fetch(boto3.client("ssm"), os.environ["CLARUS_ENV"])
    with Path("/output/parameters.json").open("x") as stream:
        json.dump(values, stream)
