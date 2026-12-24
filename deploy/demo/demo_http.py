"""Small JSON client used by the bootstrap and the verification."""

import http.client
import json
from urllib.parse import urlsplit

from demo_origins import ORIGIN

API_HOST = urlsplit(ORIGIN).netloc


def request(
    method,
    path,
    *,
    token=None,
    scheme="Token",
    body=None,
    file=None,
    host=API_HOST,
):
    headers = {"Host": host}
    if token:
        headers["Authorization"] = f"{scheme} {token}"
    if file:
        name, content = file
        headers["Content-Type"] = "multipart/form-data; boundary=clarus-demo"
        body = (
            (
                "--clarus-demo\r\nContent-Disposition: form-data; "
                f'name="file"; filename="{name}"\r\nContent-Type: text/plain\r\n\r\n'
            ).encode()
            + content
            + b"\r\n--clarus-demo--\r\n"
        )
    elif body is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(body).encode()
    connection = http.client.HTTPConnection("api", 8000, timeout=30)
    try:
        connection.request(method, path, body, headers)
        response = connection.getresponse()
        raw = response.read()
        is_json = "json" in response.getheader("Content-Type", "")
        return response.status, json.loads(raw) if is_json and raw else raw
    finally:
        connection.close()


def expect(status, *args, **kwargs):
    actual, result = request(*args, **kwargs)
    if actual != status:
        raise RuntimeError(f"{args[0]} {args[1]} returned {actual}, expected {status}.")
    return result
