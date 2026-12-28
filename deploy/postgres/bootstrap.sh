#!/bin/sh
set -eu

case "${1:-}" in
    "") bootstrap_user=clarus_admin ;;
    --legacy) bootstrap_user=clarus_local ;;
    *) exit 2 ;;
esac
: "${POSTGRES_PASSWORD:?Missing local bootstrap password}"
: "${CLARUS_OWNER_PASSWORD:?Missing local owner password}"
: "${CLARUS_APP_PASSWORD:?Missing local runtime password}"

# The image runs initdb hooks against its Unix socket before enabling TCP.
exec psql -X --quiet --no-password --set=ON_ERROR_STOP=1 \
    --host=/var/run/postgresql --port=5432 --username="$bootstrap_user" \
    --dbname=clarus_local --file=/opt/clarus-postgres/bootstrap.sql
