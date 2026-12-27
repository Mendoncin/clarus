"""Generate service-specific raw env files in the private staging directory."""

import json
import os
import sys
from pathlib import Path
from urllib.parse import quote

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "valkey"))
from prepare import prepare  # noqa: E402


def distribute(root, cfg, values):
    def write(service, env):
        if any(not str(v) or any(ord(c) < 32 for c in str(v)) for v in env.values()):
            raise ValueError("invalid environment value")
        with (root / f"{service}.env").open("x") as out:
            for k, v in env.items():
                out.write(f"{k}={v}\n")

    ssl = {"PGSSLMODE": "verify-full", "PGSSLROOTCERT": "/run/clarus/rds-ca.pem"}
    db = {
        **ssl,
        "DB_NAME": "clarus_local",
        "DB_PORT": "5432",
        "DB_HOST": cfg["DB_HOST"],
        "DJANGO_SECRET_KEY": values["django"],
    }
    for service in ("api", "worker", "reconciler"):
        user = "worker" if service == "worker" else "producer"
        write(
            service,
            db
            | {
                "DB_USER": "clarus_app",
                "DB_PASSWORD": values["app"],
                "OPENAI_API_KEY": values["openai"],
                "CELERY_BROKER_URL": f"rediss://{user}:{quote(values[user], safe='')}@broker:6379/0",
                "CACHE_URL": f"rediss://throttle:{quote(values['throttle'], safe='')}@cache:6379/0",
                "CLARUS_REDIS_CA_FILE": "/run/clarus/valkey-ca.pem",
                "CLARUS_NUM_PROXIES": "1",
                "CLARUS_TRUST_PROXY_SSL_HEADER": "true",
                "DJANGO_ALLOWED_HOSTS": cfg["PUBLIC_HOST"],
                "CLARUS_PUBLIC_BASE_URL": "https://" + cfg["PUBLIC_HOST"],
                "DJANGO_SECURE_SSL_REDIRECT": "true",
                "CLARUS_DOCUMENT_STORAGE": "s3",
                "DJANGO_SECURE_HSTS_SECONDS": "31536000",
                "DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS": "true",
                "DJANGO_SECURE_HSTS_PRELOAD": "true",
                "CLARUS_S3_CREDENTIALS": "identity",
                **{
                    k: cfg[k]
                    for k in (
                        "CLARUS_INSTITUTION_AI_RATE",
                        "CLARUS_S3_ENDPOINT",
                        "CLARUS_S3_REGION",
                        "CLARUS_S3_BUCKET",
                    )
                },
            },
        )


if __name__ == "__main__":
    os.umask(0o077)
    root = Path(sys.argv[1])
    params = root / "parameters.json"
    values = json.loads(params.read_bytes())
    params.unlink()
    distribute(root, os.environ, values)
    prepare(root, values)
