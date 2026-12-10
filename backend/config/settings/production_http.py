"""Parse production host and origin configuration before Django accepts traffic."""

import ipaddress
import re

from django.core.exceptions import ImproperlyConfigured

_DNS_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_ORIGIN = re.compile(
    r"https://(\[[0-9a-f:.]+\]|[a-z0-9.-]+)(?::([1-9][0-9]{0,4}))?",
    re.IGNORECASE | re.ASCII,
)


def _host(value):
    if not value.isascii():
        raise ValueError
    value = value.lower()
    if value.startswith("[") and value.endswith("]") and "%" not in value:
        return f"[{ipaddress.IPv6Address(value[1:-1]).compressed}]"
    try:
        return str(ipaddress.IPv4Address(value))
    except ValueError:
        labels = value.split(".")
        # Browsers treat numeric endings as IPv4, including shortened and hex forms.
        if (
            len(value) > 253
            or not all(_DNS_LABEL.fullmatch(label) for label in labels)
            or re.fullmatch(r"(?:[0-9]+|0x[0-9a-f]*)", labels[-1])
        ):
            raise ValueError from None
        return value


def allowed_hosts(raw):
    try:
        return list(dict.fromkeys(_host(host.strip(" ")) for host in raw.split(",")))
    except ValueError:
        raise ImproperlyConfigured(
            "DJANGO_ALLOWED_HOSTS requires exact DNS names, IPv4 or bracketed IPv6 "
            "addresses, without ports, wildcards or empty entries."
        ) from None


def _https_origin(raw, name):
    try:
        match = _ORIGIN.fullmatch(raw)
        if not match:
            raise ValueError
        host = _host(match[1])
        port = int(match[2]) if match[2] else 443
        if port > 65535:
            raise ValueError
    except ValueError:
        raise ImproperlyConfigured(
            f"{name} requires an exact HTTPS origin with a valid host and port."
        ) from None
    return host, f"https://{host}" + (f":{port}" if port != 443 else "")


def public_origin(raw, hosts):
    name = "CLARUS_PUBLIC_BASE_URL"
    host, origin = _https_origin(raw.removesuffix("/"), name)
    if host not in hosts:
        raise ImproperlyConfigured(f"{name} host must be in DJANGO_ALLOWED_HOSTS.")
    return origin


def csrf_origins(raw, public):
    if raw.strip(" ") == "":
        return []
    name = "DJANGO_CSRF_TRUSTED_ORIGINS"
    origins = [_https_origin(value.strip(" "), name)[1] for value in raw.split(",")]
    if any(origin != public for origin in origins):
        raise ImproperlyConfigured(f"{name} may only list CLARUS_PUBLIC_BASE_URL.")
    return [public]
