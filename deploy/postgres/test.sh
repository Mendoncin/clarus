#!/usr/bin/env bash
# Use the built local image. Both projects and all test volumes are disposable.
set -euo pipefail
cd "$(dirname "$0")/../.."
unset COMPOSE_PROFILES
workdir=$(mktemp -d)
suffix=$(basename "$workdir" | tr '[:upper:]' '[:lower:]' | tr -cd 'a-z0-9')
fresh="clarus-bk024-p1-test-$suffix"
legacy="clarus-bk024-p1-legacy-$suffix"
export CLARUS_LOCAL_IMAGE=${CLARUS_LOCAL_IMAGE:-clarus:bk024-local}
compose_overrides=()
if [[ -n "${BK024_TEST_COMPOSE_OVERRIDE:-}" ]]; then
    compose_overrides=(-f "$BK024_TEST_COMPOSE_OVERRIDE")
fi

compose() {
    local project=$1
    shift
    docker compose --env-file /dev/null -p "$project" -f compose.yaml \
        -f "$workdir/$project.yaml" "${compose_overrides[@]}" "$@"
}

cleanup() {
    local result=$?
    for project in "$fresh" "$legacy"; do
        if [[ -f "$workdir/$project.yaml" ]]; then
            compose "$project" down --volumes --remove-orphans || result=1
        fi
    done
    rm -rf -- "$workdir"
    exit "$result"
}
trap cleanup EXIT

docker image inspect "$CLARUS_LOCAL_IMAGE" >/dev/null
cat > "$workdir/$fresh.yaml" <<EOF_FRESH
services:
  postgres:
    command: [postgres, -c, cluster_name=$fresh]
  api:
    ports: !override [ "127.0.0.1::8000" ]
EOF_FRESH

admin_sql() {
    compose "$1" exec -T postgres psql -XqAt --no-password -v ON_ERROR_STOP=1 \
        -U clarus_admin -d clarus_local "${@:2}"
}

schema_snapshot() {
    compose "$fresh" exec -T postgres pg_dump --no-password -U clarus_admin -d clarus_local \
        --schema-only --restrict-key=bk024FreshSchema
}

printf 'Fresh Compose project %s\n' "$fresh"
compose "$fresh" up --no-build -d --wait postgres redis
schema_snapshot > "$workdir/schema-before.sql"
compose "$fresh" up --no-build -d --wait api worker
[[ -z "$(compose "$fresh" --profile ops ps --all --quiet migrate grants)" ]]
[[ "$(admin_sql "$fresh" --command "SELECT to_regclass('public.django_migrations') IS NULL")" == t ]]
schema_snapshot > "$workdir/schema-after.sql"
cmp "$workdir/schema-before.sql" "$workdir/schema-after.sql"
readiness_status=0
compose "$fresh" exec -T api python manage.py readiness > "$workdir/readiness-before.log" 2>&1 ||
    readiness_status=$?
[[ "$readiness_status" == 1 ]]
grep -Fx 'postgresql: ok' "$workdir/readiness-before.log"
grep -Fx 'migrations: pending_migrations' "$workdir/readiness-before.log"
printf 'Runtime startup left the schema identical with no migrate or grants containers.\n'

compose "$fresh" stop api worker
compose "$fresh" run --rm -T migrate
migration_state=$(admin_sql "$fresh" --command "SELECT count(*),
    pg_get_userbyid((SELECT relowner FROM pg_class WHERE oid = 'public.django_migrations'::regclass)),
    has_table_privilege('clarus_app', 'public.django_migrations', 'SELECT')
    FROM public.django_migrations")
[[ "$migration_state" == '59|clarus_owner|f' ]]
compose "$fresh" run --rm -T grants
[[ "$(admin_sql "$fresh" --command "SELECT has_table_privilege('clarus_app', 'public.django_migrations', 'SELECT')")" == t ]]
printf 'Explicit migrate applied 59 migrations as clarus_owner. Explicit grants restored runtime access.\n'
compose "$fresh" up --no-build -d --wait api worker
compose "$fresh" exec -T api python - < deploy/smoke.py
compose "$fresh" exec -T worker python - <<'PY'
import os

import django
from django.db import connection

django.setup()
assert "POSTGRES_PASSWORD" not in os.environ
assert "CLARUS_OWNER_PASSWORD" not in os.environ
with connection.cursor() as cursor:
    cursor.execute("SELECT session_user, current_user")
    assert cursor.fetchone() == ("clarus_app", "clarus_app")
print("Worker database login verified as clarus_app.")
PY

owner_sql() {
    compose "$fresh" run --rm --no-deps -T grants --set=ON_ERROR_STOP=1 "$@"
}

verify() {
    compose "$1" run --rm --no-deps -T grants --set=verify_only=1 --file=/opt/clarus-postgres/grants.sql
}

expect_verifier_failure() {
    local reason=$1
    if verify "$fresh" > "$workdir/drift.log" 2>&1; then
        printf 'Verifier accepted drift (%s)\n' "$reason" >&2
        return 1
    fi
    grep -F "$reason" "$workdir/drift.log"
}

# Prove initdb provisioning is repeatable and later owner DDL starts private.
compose "$fresh" exec -T postgres sh /opt/clarus-postgres/bootstrap.sh
owner_sql <<'SQL'
CREATE TABLE public.bk024_future (id serial PRIMARY KEY);
CREATE FUNCTION public.bk024_future_value() RETURNS integer LANGUAGE sql AS 'SELECT 1';
SQL
verify "$fresh"
# A migration adds a SERIAL default to an allowlisted model. Only that new
# sequence gets USAGE after reconciliation. The unrelated sequence stays private.
owner_sql --command 'ALTER TABLE public.auth_group ADD COLUMN bk024_probe serial'
expect_verifier_failure 'Domain sequence or protected routine grant drift'
compose "$fresh" run --rm --no-deps -T grants
compose "$fresh" run --rm --no-deps -T grants
verify "$fresh"
compose "$fresh" run --rm --no-deps -T -e "BK024_TEST_CLUSTER=$fresh" migrate python - < deploy/postgres/test_roles.py

# Each mutation uses only the dedicated fresh test cluster.
admin_sql "$fresh" --command 'CREATE TABLE public.bk024_wrong_owner (id integer)'
expect_verifier_failure 'Domain ownership drift: bk024_wrong_owner'
admin_sql "$fresh" --command 'DROP TABLE public.bk024_wrong_owner'
admin_sql "$fresh" --command 'GRANT UPDATE (name) ON public.django_migrations TO clarus_app'
expect_verifier_failure 'Column grant drift: django_migrations'
admin_sql "$fresh" --command 'GRANT clarus_owner TO clarus_app WITH INHERIT FALSE, SET TRUE'
expect_verifier_failure 'Clarus role attributes or memberships have drifted'
admin_sql "$fresh" --command 'REVOKE clarus_owner FROM clarus_app'
compose "$fresh" run --rm --no-deps -T grants 2>&1 | tee "$workdir/correct.log"
grep -F 'Grant drift before correction: Column grant drift: django_migrations' "$workdir/correct.log"
verify "$fresh"
owner_sql --command 'ALTER DEFAULT PRIVILEGES FOR ROLE clarus_owner GRANT SELECT ON TABLES TO clarus_app'
expect_verifier_failure 'Default privilege drift for clarus_owner'
compose "$fresh" run --rm --no-deps -T grants
verify "$fresh"

# Simulate the Phase 1 configuration on a second volume and keep its data.
cat > "$workdir/$legacy.yaml" <<EOF_LEGACY
services:
  postgres:
    command: [postgres, -c, cluster_name=$legacy]
    environment:
      POSTGRES_USER: clarus_local
      POSTGRES_PASSWORD: clarus-local-synthetic-db
    volumes: !override
      - postgres:/var/lib/postgresql
EOF_LEGACY
printf 'Legacy Compose project %s\n' "$legacy"
compose "$legacy" up --no-build -d --wait postgres
compose "$legacy" run --rm --no-deps -T -e DB_USER=clarus_local \
    -e DB_PASSWORD=clarus-local-synthetic-db migrate
legacy_sql() {
    compose "$legacy" exec -T postgres psql -XqAt --no-password -v ON_ERROR_STOP=1 \
        -U clarus_local -d clarus_local "$@"
}
legacy_sql --command "INSERT INTO public.institutions_institution (name, slug, is_active, created_at, updated_at)
                      VALUES ('BK-024 old volume', 'bk024-old-volume', true, now(), now())"
before=$(legacy_sql --command 'SELECT system_identifier FROM pg_control_system()')
printf 'services: {}\n' > "$workdir/$legacy.yaml"
compose "$legacy" up --no-build -d --wait postgres
compose "$legacy" exec -T postgres sh /opt/clarus-postgres/bootstrap.sh --legacy
compose "$legacy" exec -T postgres sh /opt/clarus-postgres/bootstrap.sh
compose "$legacy" run --rm --no-deps -T migrate
compose "$legacy" run --rm --no-deps -T grants
verify "$legacy"
after=$(admin_sql "$legacy" --command 'SELECT system_identifier FROM pg_control_system()')
[[ "$before" == "$after" ]]
result=$(compose "$legacy" exec -T postgres sh -eu -c '
    export PGPASSWORD="$CLARUS_APP_PASSWORD"
    psql -XqAt --no-password -v ON_ERROR_STOP=1 -h 127.0.0.1 -U clarus_app -d clarus_local -c "$1"
' sh "SELECT current_user, slug FROM public.institutions_institution WHERE slug = 'bk024-old-volume'")
[[ "$result" == 'clarus_app|bk024-old-volume' ]]
printf 'Legacy volume identity and preexisting data verified after conversion.\n'
