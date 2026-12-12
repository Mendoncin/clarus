#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../../.."

if [[ $# == 0 ]]; then
    server=18.7
    vector=0.8.6
elif [[ $# == 1 && $1 == --baseline ]]; then
    server=18.6
    vector=0.8.7
else
    printf 'Usage: bash deploy/postgres/p2/verify.sh [--baseline]\n' >&2
    exit 2
fi

unset COMPOSE_PROFILES
CLARUS_LOCAL_IMAGE=$(docker image inspect --format '{{.Id}}' "${CLARUS_LOCAL_IMAGE:?Select the built Clarus image}")
CLARUS_P2_POSTGRES_IMAGE=$(docker image inspect --format '{{.Id}}' "${CLARUS_P2_POSTGRES_IMAGE:?Select the P2 PostgreSQL image}")
export CLARUS_LOCAL_IMAGE CLARUS_P2_POSTGRES_IMAGE
docker image inspect --format '{{.Id}} {{.Os}}/{{.Architecture}}' \
    "$CLARUS_LOCAL_IMAGE" "$CLARUS_P2_POSTGRES_IMAGE"

workdir=$(mktemp -d)
project="clarus-bk024-p2-${workdir##*.}"
project=${project,,}
compose() {
    docker compose --env-file /dev/null -p "$project" -f compose.yaml -f compose.bk024-p2.yaml "$@"
}
project_resources() {
    local label="label=com.docker.compose.project=$project"
    docker ps -aq --filter "$label"
    docker network ls -q --filter "$label"
    docker volume ls -q --filter "$label"
}

cleanup() {
    local status=$?
    if [[ ${started:-} == yes ]]; then
        if [[ $status != 0 ]]; then
            compose logs --no-color --tail=60 || true
        fi
        local volume owner
        for volume in postgres media; do
            if owner=$(docker volume inspect --format '{{index .Labels "com.docker.compose.project"}}' "${project}_$volume" 2>/dev/null); then
                if [[ $owner != "$project" ]]; then
                    printf 'Refusing cleanup of volume with unexpected owner: %s\n' "${project}_$volume" >&2
                    exit 1
                fi
            fi
        done
        compose down --volumes --remove-orphans || status=1
        local remaining
        remaining=$(project_resources) || status=1
        if [[ -n $remaining ]]; then
            printf 'Resources remain for %s\n%s\n' "$project" "$remaining" >&2
            status=1
        fi
    fi
    rmdir -- "$workdir"
    exit "$status"
}
trap cleanup EXIT

existing=$(project_resources)
volumes=$(docker volume ls -q)
if [[ -n $existing ]] || grep -Fxq -e "${project}_postgres" -e "${project}_media" <<< "$volumes"; then
    printf 'Project already has resources: %s\n' "$project" >&2
    exit 1
fi
printf 'Disposable project %s\n' "$project"
started=yes

admin_sql() {
    compose exec -T postgres psql -XqAt --no-password -v ON_ERROR_STOP=1 \
        -U clarus_admin -d clarus_local "$@"
}

compose up --no-build -d --wait postgres redis
admin_sql -c 'SELECT version()' -c 'SHOW server_version' -c "
    SELECT name, default_version, installed_version
    FROM pg_available_extensions WHERE name = 'vector'" -c "
    SELECT extversion FROM pg_extension WHERE extname = 'vector'"
[[ "$(admin_sql -c 'SHOW cluster_name')" == "$project" ]]
[[ "$(admin_sql -c 'SHOW server_version_num')" == "18000${server#18.}" ]]
[[ "$(admin_sql -c "
    SELECT a.default_version, e.extversion, pg_get_userbyid(e.extowner),
           to_regclass('public.django_migrations') IS NULL
    FROM pg_extension e JOIN pg_available_extensions a ON a.name = e.extname
    WHERE e.extname = 'vector'")" == "$vector|$vector|clarus_admin|t" ]]
printf 'Bootstrap installed vector before the first migration.\n'

compose run --rm -T migrate
[[ "$(admin_sql -c "
    SELECT count(*), pg_get_userbyid(c.relowner),
           has_table_privilege('clarus_app', c.oid, 'SELECT')
    FROM django_migrations CROSS JOIN pg_class c
    WHERE c.oid = 'public.django_migrations'::regclass
    GROUP BY c.relowner, c.oid")" == '58|clarus_owner|f' ]]
printf '58 migrations applied with clarus_owner ownership and grants still pending.\n'

[[ "$(compose run --rm --no-deps -T grants -At -c 'SELECT session_user, current_user')" == 'clarus_owner|clarus_owner' ]]
compose run --rm --no-deps -T grants
compose run --rm --no-deps -T grants --set=verify_only=1 --file=/opt/clarus-postgres/grants.sql
printf 'Grants applied and verified as clarus_owner.\n'
compose up --no-build -d --wait api worker
compose exec -T api python - < deploy/smoke.py
compose exec -T -e "BK024_P2_TEST_CLUSTER=$project" api python - < deploy/postgres/p2/check_vectors.py
