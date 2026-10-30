"""Shared validation for public configuration (API, model and Admin)."""

import ipaddress
import re
from urllib.parse import urlsplit

from django.conf import settings
from django.core.exceptions import ValidationError


def normalize_origins(values):
    if not isinstance(values, list) or len(values) > 10:
        raise ValidationError("Provide a list of at most 10 exact origins.")
    result = []
    for value in values:
        try:
            if (
                not isinstance(value, str)
                or not value
                or any(c.isspace() for c in value)
            ):
                raise ValueError
            if any(c in value for c in ("*", "\\", "?", "#", "%")):
                raise ValueError
            url = urlsplit(value)
            if url.scheme.lower() not in ("http", "https") or url.path not in ("", "/"):
                raise ValueError
            if url.username is not None or url.password is not None or not url.hostname:
                raise ValueError
            # urlsplit tolerates suffixes after a closing IPv6 bracket. Require
            # the entire authority to be exactly host[:port] before canonicalizing.
            if not re.fullmatch(
                r"(?:\[[0-9a-fA-F:.]+\]|[^:\[\]]+)(?::[0-9]+)?", url.netloc
            ):
                raise ValueError
            host = url.hostname.encode("idna").decode("ascii").lower()
            try:
                address = ipaddress.ip_address(host)
                loopback = address.is_loopback
                host = (
                    f"[{address.compressed}]" if address.version == 6 else str(address)
                )
            except ValueError:
                if len(host) > 253 or not all(
                    re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                    for label in host.split(".")
                ):
                    raise ValueError from None
                loopback = host == "localhost"
            port = url.port
            if port is not None and not 1 <= port <= 65535:
                raise ValueError
            if url.netloc.endswith(":"):
                raise ValueError
            if url.scheme == "http" and not (
                settings.DEBUG
                and settings.CLARUS_WIDGET_ALLOW_HTTP_LOOPBACK
                and loopback
            ):
                raise ValueError
            default_port = 443 if url.scheme == "https" else 80
            origin = f"{url.scheme.lower()}://{host}" + (
                f":{port}" if port is not None and port != default_port else ""
            )
        except (ValueError, UnicodeError):
            raise ValidationError(
                "Invalid embedding origin; use exact HTTPS origins (no paths or wildcards)."
            ) from None
        if origin not in result:
            result.append(origin)
    return result


def validate_origins(value):
    normalize_origins(value)


def validate_color(value):
    if value and not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        raise ValidationError("Use #RRGGBB or an empty value.")
