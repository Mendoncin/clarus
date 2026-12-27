#!/bin/bash
# Only the PostgreSQL container created here and local Moto are used.
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
tmp=$(mktemp -d)
cid=
cleanup() {
    if [[ -n $cid ]]; then
        docker rm -f "$cid" >/dev/null
    fi
    rm -rf -- "$tmp"
}
trap cleanup EXIT
pg=pgvector/pgvector:pg18@sha256:2358fcba361ed2233a5ed81b5fe4ca779ccb304120ce531a3bf51c0ed7e2bc11
socket=${DOCKER_HOST:-$(docker context inspect --format '{{.Endpoints.docker.Host}}')}
[[ $socket == unix:///* ]]
cid=$(docker run -d --rm --publish 127.0.0.1::5432 \
    --env POSTGRES_PASSWORD=synthetic-laboratory-only --tmpfs /var/lib/postgresql "$pg")
port=$(docker port "$cid" 5432/tcp)
[[ $port =~ ^127\.0\.0\.1:([0-9]+)$ ]]
port=${BASH_REMATCH[1]}
for attempt in {1..60}; do
    if docker exec "$cid" pg_isready -h 127.0.0.1 -U postgres -q; then
        break
    fi
    sleep 1
done
docker exec "$cid" pg_isready -h 127.0.0.1 -U postgres -q
docker exec "$cid" createdb -U postgres clarus_source
docker exec "$cid" createdb -U postgres clarus_restored
exec_path=${PYTHON:-python}
env -i PATH="$PATH" HOME="$tmp" \
    DOCKER_HOST="$socket" \
    PYTHONPATH="$root/backend:$root/ops/backup" PYTHON_DOTENV_DISABLED=1 \
    DJANGO_SETTINGS_MODULE=config.settings.test \
    DB_HOST=127.0.0.1 DB_PORT="$port" DB_NAME=clarus_source DB_USER=postgres \
    DB_PASSWORD=synthetic-laboratory-only AWS_EC2_METADATA_DISABLED=true \
    MOTO_S3_CUSTOM_ENDPOINTS=http://127.0.0.1:49999 S3_IGNORE_SUBDOMAIN_BUCKETNAME=true \
    "$exec_path" "$root/tools/ci/c5-restore.py" "$cid" "$tmp"
