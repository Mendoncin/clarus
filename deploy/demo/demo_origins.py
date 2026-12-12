"""Loopback origins shared by the demonstration's processes."""

import os


def loopback_origin(variable, default):
    port = os.environ.get(variable, str(default))
    if not (port.isascii() and port.isdecimal() and 4 <= len(port) <= 5):
        raise ValueError(f"{variable} requires a loopback HTTP port.")
    if not 1024 <= int(port) <= 65535 or port != str(int(port)):
        raise ValueError(f"{variable} requires a loopback HTTP port.")
    return f"http://localhost:{port}"


ORIGIN = loopback_origin("DEMO_API_PORT", 18080)
HOST_PAGE_ORIGIN = loopback_origin("DEMO_HOST_PAGE_PORT", 18081)
