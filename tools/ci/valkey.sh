#!/usr/bin/env bash
# valkey.sh EVIDENCE: TLS, ACL and end-to-end smoke of the P4 overlay.
# Follows docs/bk-024-p4-valkey-celery.md on a disposable Compose project.
# The generated keys are 0600 files owned by the caller and Valkey runs with that
# same UID, so the Docker daemon must be rootful. Never change host permissions
# to make it work elsewhere: run it on the hosted runner.
set -euo pipefail
cd "$(dirname "$0")/../.."
umask 077
evidence=${1:?new evidence directory required}
if [[ -n $(docker info --format '{{range .SecurityOptions}}{{println .}}{{end}}' | grep -F rootless) ]]; then
    echo 'ENV: rootless Docker cannot read the private Valkey inputs. Not run.' >&2
    exit 3
fi
mkdir -p "$evidence"
unset COMPOSE_PROFILES
project="clarus-bk024-p4-ci$(openssl rand -hex 5)"
input=$(python deploy/bk024-p4/prepare.py)
export CLARUS_LOCAL_IMAGE=${CLARUS_LOCAL_IMAGE:?image built from this commit required}

compose() {
    docker compose --env-file "$input/compose.env" -p "$project" \
        -f compose.yaml -f compose.bk024-p4.yaml "$@"
}
probe() {
    compose run --rm -T --no-deps --user "$(id -u):$(id -g)" -e PYTHONPATH=/app \
        -v "$input/compose.env:/run/p4-probe.env:ro" \
        -v "$PWD/deploy/bk024-p4:/opt/p4:ro" api python /opt/p4/probes.py "$@"
}
step() {
    local name=$1
    shift
    if "$@" > "$evidence/$name.log" 2>&1; then
        printf 'ok   %s\n' "$name" | tee -a "$evidence/steps.txt"
    else
        printf 'FAIL %s\n' "$name" | tee -a "$evidence/steps.txt"
        tail -40 "$evidence/$name.log" >&2
        return 1
    fi
}
cleanup() {
    local result=$?
    trap - EXIT
    # Passwords and keys stay in $input. Service logs carry neither.
    compose logs --no-color --timestamps > "$evidence/services.log" 2>&1 || true
    compose down --volumes --remove-orphans > "$evidence/down.log" 2>&1 || result=1
    # No synthetic credential may leave with the evidence.
    if sed -n 's#^[A-Z0-9_]*=.*:\([^@/]*\)@.*#\1#p; s#^CLARUS_P4_DISABLED_PASSWORD=##p' \
        "$input/compose.env" | grep -rqF -f - "$evidence"; then
        echo 'FAIL synthetic credential found in the evidence. Evidence removed.' >&2
        find "$evidence" -type f -delete
        result=1
    fi
    rm -rf -- "$input"
    exit "$result"
}
trap cleanup EXIT
trap 'exit 143' TERM

step services compose up --no-build -d --wait postgres broker cache
step migrate compose run --rm -T migrate
step grants compose run --rm -T grants
step runtime compose up --no-build -d --wait api worker
smoke() { compose exec -T api python - < deploy/smoke.py; }
step smoke smoke
# CA, host name, disabled default user, command and namespace matrix per identity.
step transport probe transport
step defaults probe defaults
step cache-concurrency probe cache-concurrency
step queue-state probe queue-state
cat > "$input/expired.yaml" <<'YAML'
services:
  cache:
    command: [valkey-server, /run/valkey/valkey.conf, --maxmemory, 24mb,
              --appendonly, "yes", --appendfsync, always,
              --tls-cert-file, /run/valkey/expired.pem]
YAML
step expired-start compose -f "$input/expired.yaml" up -d --no-build --no-deps cache
step expired-refused probe expired
step recovered-start compose up -d --no-build --wait --no-deps cache
step recovered-transport probe transport
