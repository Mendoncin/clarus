"""Build the runtime image locally and check what it contains. Never publishes.

image.py TAG [--evidence FILE]
"""

import argparse
import hashlib
import json
import re
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# Image path and its source in the repository.
SOURCES = {
    "/app/apps/": "backend/apps/",
    "/app/config/": "backend/config/",
    "/opt/clarus/reconcile_periodic.py": "deploy/bk024-p4/reconcile_periodic.py",
    "/opt/clarus/worker_supervisor.py": "deploy/bk024-p4/worker_supervisor.py",
    "/app/manage.py": "backend/manage.py",
    "/app/gunicorn.conf.py": "deploy/gunicorn.conf.py",
}
# Runs inside the image: file digests, installed versions and unmet requirements.
INSPECT = r"""
import hashlib, json, sys
from importlib.metadata import distributions
from pathlib import Path
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name as name

roots = [Path(p) for p in json.loads(sys.argv[1])]
paths = [p for r in roots for p in ([r] if r.is_file() else r.rglob("*")) if p.is_file()]
assert {p.name for p in Path("/opt/clarus").iterdir()} == {"worker_supervisor.py", "reconcile_periodic.py"}
assert {p.name for p in Path("/app").iterdir()} == {"manage.py","gunicorn.conf.py","apps","config","staticfiles"}
assert not any(p.name.startswith(".env") or p.suffix in {".key",".pem",".p12",".pfx"} for p in Path("/app").rglob("*"))
found = {name(d.metadata["Name"]): d for d in distributions()}
broken = []
for key, dist in found.items():
    for text in dist.requires or ():
        need = Requirement(text)
        if need.marker and not need.marker.evaluate({"extra": ""}):
            continue
        have = found.get(name(need.name))
        if have is None or not need.specifier.contains(have.version, prereleases=True):
            broken.append(f"{key} requires {text}")
print(json.dumps({
    "python": sys.version.split()[0],
    "files": {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths},
    "installed": {key: d.version for key, d in found.items()},
    "broken": broken,
}))
"""
PRODUCTION = {
    "DJANGO_SECRET_KEY": "ci-synthetic-9f2c71d4ab6e4835b0c7d1e8f6a35c42-not-a-credential",
    "DJANGO_ALLOWED_HOSTS": "clarus.example",
    "CLARUS_PUBLIC_BASE_URL": "https://clarus.example",
    "DJANGO_SECURE_SSL_REDIRECT": "true",
    "DJANGO_SECURE_HSTS_SECONDS": "31536000",
    "DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS": "true",
    "DJANGO_SECURE_HSTS_PRELOAD": "true",
    "CLARUS_NUM_PROXIES": "1",
    "CLARUS_TRUST_PROXY_SSL_HEADER": "true",
    "CLARUS_INSTITUTION_AI_RATE": "100/hour",
    "OPENAI_API_KEY": "ci-synthetic-not-a-key",
    "CELERY_BROKER_URL": "rediss://producer:ci-synthetic-a@broker.example:6379/0",
    "CACHE_URL": "rediss://throttle:ci-synthetic-b@cache.example:6379/0",
    "CLARUS_REDIS_CA_FILE": "/run/clarus/ca.pem",
    "CLARUS_DOCUMENT_STORAGE": "s3",
    "CLARUS_S3_ENDPOINT": "https://s3.sa-east-1.amazonaws.com",
    "CLARUS_S3_REGION": "sa-east-1",
    "CLARUS_S3_BUCKET": "clarus-ci-synthetic",
    "CLARUS_S3_CREDENTIALS": "static",
    "CLARUS_S3_ACCESS_KEY_ID": "ci-synthetic",
    "CLARUS_S3_SECRET_ACCESS_KEY": "ci-synthetic",
    "DB_NAME": "clarus",
    "DB_USER": "clarus_app",
    "DB_PASSWORD": "ci-synthetic",
    "DB_HOST": "db.example",
    "DB_PORT": "5432",
}


def run(*command, **options):
    return subprocess.run(command, text=True, capture_output=True, **options)


def output(*command, **options):
    result = run(*command, **options)
    if result.returncode:
        raise SystemExit(f"{' '.join(command[:3])} failed:\n{result.stderr[-4000:]}")
    return result.stdout.strip()


def require(condition, message):
    if not condition:
        raise SystemExit("FAIL " + message)
    print("ok  ", message, flush=True)


def locked():
    text = (ROOT / "requirements.lock").read_text("utf-8")
    pins = re.findall(r"^([A-Za-z0-9._-]+)(?:\[.*?\])?==([^\s\\]+)", text, re.MULTILINE)
    return {re.sub(r"[-_.]+", "-", name).lower(): version for name, version in pins}


def build(tag):
    require(
        output("git", "status", "--porcelain", cwd=ROOT) == "",
        "clean tree, so the revision describes the build context",
    )
    revision = output("git", "rev-parse", "HEAD", cwd=ROOT)
    command = ["docker", "build", "--build-arg", f"VCS_REF={revision}", "-t", tag, "."]
    if subprocess.run(command, cwd=ROOT).returncode:
        raise SystemExit("FAIL image build, including its hashed install and pip check")
    label = output(
        "docker", "image", "inspect", "--format",
        '{{index .Config.Labels "org.opencontainers.image.revision"}}', tag,
    )  # fmt: skip
    require(label == revision, f"revision label equals the built commit {revision}")
    labels = json.loads(
        output("docker", "image", "inspect", "--format", "{{json .Config.Labels}}", tag)
    )
    require(
        labels.get("org.opencontainers.image.source")
        == "https://github.com/Mendoncin/clarus"
        and labels.get("org.clarus.capture-contract")
        == "clarus.capture-source/bk-024/7"
        and labels.get("org.opencontainers.image.version")
        and labels.get("org.opencontainers.image.created"),
        "source, contract, version and creation labels present",
    )
    require(
        output("docker", "image", "inspect", "--format", "{{.Config.User}}", tag)
        == "10001:10001",
        "runtime user and group",
    )
    return revision


def check_contents(tag, revision):
    found = json.loads(
        output(
            "docker",
            "run",
            "--rm",
            "--network",
            "none",
            tag,
            "python",
            "-c",
            INSPECT,
            json.dumps(list(SOURCES)),
        )  # fmt: skip
    )
    built = {}
    for path, digest in found["files"].items():
        prefix = next(p for p in SOURCES if path.startswith(p))
        built[SOURCES[prefix] + path.removeprefix(prefix)] = digest
    tracked = output(
        "git", "ls-tree", "-r", "--name-only", revision, "--", *SOURCES.values(),
        cwd=ROOT,
    ).splitlines()  # fmt: skip
    require(set(built) <= set(tracked), "every application file is tracked")
    missing = {p for p in tracked if p.endswith(".py")} - set(built)
    require(not missing, "every tracked Python module is in the image")
    for path, digest in built.items():
        blob = subprocess.check_output(["git", "show", f"{revision}:{path}"], cwd=ROOT)
        if hashlib.sha256(blob).hexdigest() != digest:
            raise SystemExit(f"FAIL {path} differs from {revision}")
    require(True, f"{len(built)} application files match the commit byte for byte")
    require(
        found["installed"] == locked(), "installed versions equal requirements.lock"
    )
    require(not found["broken"], "no unmet requirement in the final image")
    return found


def check_production(tag):
    def deploy_check(environment):
        options = [f"--env={name}={value}" for name, value in environment.items()]
        return run(
            "docker", "run", "--rm", "--network", "none",
            "--volume", f"{directory}/ca.pem:/run/clarus/ca.pem:ro", *options, tag,
            "python", "manage.py", "check", "--deploy", "--fail-level", "WARNING",
        )  # fmt: skip

    with tempfile.TemporaryDirectory() as directory:
        output(
            "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
            "-subj", "/CN=Clarus CI synthetic CA", "-keyout", "/dev/null",
            "-out", "ca.pem", cwd=directory,
        )  # fmt: skip
        Path(directory).chmod(0o755)
        (Path(directory) / "ca.pem").chmod(0o444)
        result = deploy_check(PRODUCTION)
        print(result.stdout.strip(), result.stderr.strip()[-3000:], sep="\n")
        require(result.returncode == 0, "check --deploy accepts the synthetic settings")
        # The check must be able to fail, or its success means nothing.
        for name, value in (
            ("DJANGO_SECRET_KEY", "change-me"),
            ("CACHE_URL", "redis://cache.example:6379/0"),
            ("DJANGO_SECURE_HSTS_SECONDS", "0"),
        ):
            result = deploy_check(PRODUCTION | {name: value})
            require(result.returncode != 0, f"check --deploy refuses unsafe {name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("tag")
    parser.add_argument("--evidence", type=Path)
    args = parser.parse_args()
    revision = build(args.tag)
    found = check_contents(args.tag, revision)
    check_production(args.tag)
    if args.evidence:
        image = output("docker", "image", "inspect", "--format", "{{.Id}}", args.tag)
        args.evidence.write_text(
            json.dumps({"revision": revision, "image": image, **found}, indent=2)
        )


if __name__ == "__main__":
    main()
