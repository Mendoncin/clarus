"""Settings for the private document source store."""

import ipaddress
import os
import re
import ssl
from urllib.parse import urlsplit

from django.core.exceptions import ImproperlyConfigured


def _integer(env, name, default, maximum):
    try:
        value = int(env.get(name, default))
        if 1 <= value <= maximum:
            return value
    except ValueError:
        pass
    raise ImproperlyConfigured(f"{name} must be an integer between 1 and {maximum}.")


def _endpoint(raw, production):
    try:
        endpoint = urlsplit(raw)
        port = endpoint.port
        host = endpoint.hostname or ""
        if (
            not host
            or endpoint.username is not None
            or endpoint.password is not None
            or endpoint.path not in ("", "/")
            or endpoint.query
            or endpoint.fragment
            or any(char.isspace() for char in raw)
            or not re.fullmatch(r"[a-z0-9.:-]+", host)
            or port == 0
            or "?" in raw
            or "#" in raw
            or any(ord(ch) < 33 or ord(ch) == 127 for ch in raw)
            or endpoint.netloc.endswith(":")
            or (
                "]" in endpoint.netloc
                and not re.fullmatch(r"\[[0-9A-Fa-f:]+\](?::[0-9]+)?", endpoint.netloc)
            )
        ):
            raise ValueError
    except ValueError:
        raise ImproperlyConfigured(
            "CLARUS_S3_ENDPOINT must be a valid service origin."
        ) from None

    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = None
    labels = host.rstrip(".").split(".")
    if production and (
        endpoint.scheme != "https"
        or (address is not None and not address.is_global)
        or (
            address is None
            and (
                len(labels) < 2
                or len(host) > 253
                or host.endswith(".")
                or not re.search("[a-z]", labels[-1])
                or re.fullmatch("0x[0-9a-f]+", labels[-1])
                or any(
                    not re.fullmatch("[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                    for label in labels
                )
            )
        )
        or labels[-1] in {"localhost", "local", "test", "invalid", "example"}
        or any(label in {"moto", "motoserver"} for label in labels)
    ):
        raise ImproperlyConfigured(
            "CLARUS_S3_ENDPOINT must be a production HTTPS origin."
        )
    if endpoint.scheme != "https" and not (
        endpoint.scheme == "http" and address is not None and address.is_loopback
    ):
        raise ImproperlyConfigured(
            "CLARUS_S3_ENDPOINT requires HTTPS outside local loopback."
        )
    normalized = f"[{host}]" if ":" in host else host
    if port is not None and (endpoint.scheme, port) not in (
        ("https", 443),
        ("http", 80),
    ):
        normalized += f":{port}"
    return f"{endpoint.scheme}://{normalized}"


def document_storages(base, *, production=False, env=None):
    env = os.environ if env is None else env
    backend = env.get("CLARUS_DOCUMENT_STORAGE", "filesystem")
    if production and backend != "s3":
        raise ImproperlyConfigured("CLARUS_DOCUMENT_STORAGE=s3 is required.")
    if backend == "filesystem":
        if any(key.startswith("CLARUS_S3_") for key in env):
            raise ImproperlyConfigured("S3 options conflict with filesystem.")
        return base
    if backend != "s3":
        raise ImproperlyConfigured("CLARUS_DOCUMENT_STORAGE must be filesystem or s3.")

    bucket = env.get("CLARUS_S3_BUCKET", "")
    if (
        not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]", bucket)
        or bucket.startswith(("xn--", "sthree-", "amzn-s3-demo-"))
        or bucket.endswith(("-s3alias", "--ol-s3", "--x-s3", "--table-s3"))
    ):
        raise ImproperlyConfigured(
            "CLARUS_S3_BUCKET must be a general purpose bucket name without dots."
        )
    region = env.get("CLARUS_S3_REGION", "")
    if not re.fullmatch(r"[a-z][a-z0-9-]{1,30}[a-z0-9]", region):
        raise ImproperlyConfigured("CLARUS_S3_REGION is required.")
    endpoint = _endpoint(env.get("CLARUS_S3_ENDPOINT", ""), production)

    addressing = env.get("CLARUS_S3_ADDRESSING_STYLE", "path")
    if addressing not in {"path", "virtual"}:
        raise ImproperlyConfigured(
            "CLARUS_S3_ADDRESSING_STYLE must be path or virtual."
        )
    if addressing == "virtual" and (
        endpoint.startswith("http://")
        or ":" in urlsplit(endpoint).hostname
        or re.fullmatch(r"[0-9.]+", urlsplit(endpoint).hostname)
    ):
        raise ImproperlyConfigured(
            "Virtual addressing requires a DNS endpoint over HTTPS."
        )

    if any(
        name in env
        for name in ("CLARUS_S3_ACL", "CLARUS_S3_PUBLIC_URL", "CLARUS_S3_VERIFY_TLS")
    ):
        raise ImproperlyConfigured(
            "S3 ACL, public URL and TLS verification overrides are unsupported."
        )
    verify = env.get("CLARUS_S3_CA_FILE") or True
    if verify is not True:
        try:
            ssl.create_default_context(cafile=verify)
        except (OSError, ValueError):
            raise ImproperlyConfigured(
                "CLARUS_S3_CA_FILE must contain a readable CA bundle."
            ) from None

    mode = env.get("CLARUS_S3_CREDENTIALS", "")
    credentials = {
        "aws_access_key_id": env.get("CLARUS_S3_ACCESS_KEY_ID"),
        "aws_secret_access_key": env.get("CLARUS_S3_SECRET_ACCESS_KEY"),
        "aws_session_token": env.get("CLARUS_S3_SESSION_TOKEN"),
    }
    if mode == "static":
        if not all(
            credentials[name] for name in ("aws_access_key_id", "aws_secret_access_key")
        ) or any(
            value is not None and (not value or any(char.isspace() for char in value))
            for value in credentials.values()
        ):
            raise ImproperlyConfigured(
                "S3 static credentials require a compatible access key and secret."
            )
    elif mode == "identity" and endpoint.startswith("https://"):
        if (
            any(value is not None for value in credentials.values())
            or bool(env.get("AWS_ACCESS_KEY_ID"))
            != bool(env.get("AWS_SECRET_ACCESS_KEY"))
            or (env.get("AWS_SESSION_TOKEN") and not env.get("AWS_ACCESS_KEY_ID"))
        ):
            raise ImproperlyConfigured("S3 identity credentials are inconsistent.")
        credentials = {}
    else:
        raise ImproperlyConfigured(
            "CLARUS_S3_CREDENTIALS must select static or an HTTPS identity provider."
        )

    return {
        **base,
        "document_objects": {
            "BACKEND": "apps.documents.s3_storage.PrivateDocumentStorage",
            "OPTIONS": {
                "bucket": bucket,
                "region": region,
                "endpoint": endpoint,
                "addressing": addressing,
                "verify": verify,
                "credentials": credentials,
                "connect_timeout": _integer(env, "CLARUS_S3_CONNECT_TIMEOUT", 3, 10),
                "read_timeout": _integer(env, "CLARUS_S3_READ_TIMEOUT", 10, 30),
                "put_attempts": _integer(env, "CLARUS_S3_PUT_ATTEMPTS", 2, 3),
            },
        },
    }
