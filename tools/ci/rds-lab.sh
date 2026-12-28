#!/bin/bash
# Isolated dedicated cluster. No published ports or host data volumes.
set -euo pipefail
umask 077
tmp=$(mktemp -d "${XDG_RUNTIME_DIR:-/dev/shm}/clarus-rds.XXXXXXXX")
name=clarus-rds-${tmp##*.}
net=${name,,}
name=$net-db
app_image=${1:?}
cleanup() {
  docker rm -fv "$net-s3" >/dev/null 2>&1 || true
  docker rm -fv "$name" >/dev/null 2>&1 || true
  docker network rm "$net" >/dev/null 2>&1 || true
  if [[ -d $tmp/runtime ]]; then docker run --rm --network none --user 0:0 -v "$tmp:/lab" "$app_image" sh -c "rm -rf /lab/runtime /lab/cache /lab/broker /lab/caddy /lab/static"; fi
  docker image rm "$net-moto:lab" >/dev/null 2>&1 || true
  rm -rf "$tmp"
}
trap cleanup EXIT
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=db -addext subjectAltName=DNS:db -out "$tmp/ca.pem" -keyout "$tmp/server.key" >/dev/null 2>&1
chmod 444 "$tmp/ca.pem"
docker network create --internal "$net" >/dev/null
pg=pgvector/pgvector:pg18@sha256:2358fcba361ed2233a5ed81b5fe4ca779ccb304120ce531a3bf51c0ed7e2bc11
docker create --name "$name" --network "$net" --network-alias db --tmpfs /var/lib/postgresql \
  --env POSTGRES_HOST_AUTH_METHOD=trust "$pg" sh -ec '
    echo "trusted = true" >> "$(pg_config --sharedir)/extension/vector.control"
    chown postgres:postgres /tmp/server.key
    chmod 600 /tmp/server.key
    exec docker-entrypoint.sh postgres -c ssl=on -c ssl_cert_file=/tmp/ca.pem -c ssl_key_file=/tmp/server.key
  ' >/dev/null
for role in admin owner app; do openssl rand -hex 32 > "$tmp/$role.password"; done
for file in server.key ca.pem admin.password owner.password app.password; do docker cp "$tmp/$file" "$name:/tmp/$file"; done
for file in ops/postgres/bootstrap ops/postgres/bootstrap.sql deploy/postgres/{defaults,grants}.sql; do docker cp "$file" "$name:/tmp/"; done
docker start "$name" >/dev/null
for ((i=0;i<60;i++)); do docker exec "$name" pg_isready -h db -U postgres >/dev/null && break; sleep 1; done
psql=(docker exec -i "$name" psql -X -q -w -v ON_ERROR_STOP=1)
"${psql[@]}" -U postgres <<'SQL'
CREATE ROLE clarus_admin LOGIN CREATEDB CREATEROLE;
CREATE DATABASE clarus_local OWNER clarus_admin;
ALTER DATABASE postgres OWNER TO clarus_admin;
ALTER DATABASE template1 OWNER TO clarus_admin;
SQL
# Enable SCRAM for all TCP connections before qualifying the limited administrator.
docker exec -i "$name" sh -es <<'FIXTURE'
export ADMIN_SECRET=$(cat /tmp/admin.password)
export OWNER_SECRET=$(cat /tmp/owner.password)
export APP_SECRET=$(cat /tmp/app.password)
psql -U postgres -X -q -v ON_ERROR_STOP=1 <<'SQL'
\getenv admin ADMIN_SECRET
\getenv owner OWNER_SECRET
\getenv app APP_SECRET
ALTER ROLE clarus_admin PASSWORD :'admin';
CREATE ROLE lab_owner_verifier PASSWORD :'owner';
CREATE ROLE lab_app_verifier PASSWORD :'app';
SQL
CLARUS_OWNER_SCRAM=$(psql -U postgres -Atqc "SELECT rolpassword FROM pg_authid WHERE rolname='lab_owner_verifier'")
CLARUS_APP_SCRAM=$(psql -U postgres -Atqc "SELECT rolpassword FROM pg_authid WHERE rolname='lab_app_verifier'")
export CLARUS_OWNER_SCRAM CLARUS_APP_SCRAM
hba=$(psql -U postgres -Atqc 'show hba_file')
sed -i '/^host/s/trust$/scram-sha-256/' "$hba"
psql -U postgres -qc 'select pg_reload_conf()' >/dev/null
umask 077
export PGPASSFILE=/tmp/lab.pgpass PGHOST=db PGSSLROOTCERT=/tmp/ca.pem
export PGHOSTADDR=$(getent ahostsv4 db | awk 'NR==1{print $1}')
printf 'db:5432:clarus_local:clarus_admin:%s\ndb:5432:clarus_local:clarus_owner:%s\n' "$ADMIN_SECRET" "$OWNER_SECRET" > "$PGPASSFILE"
for pass in 1 2; do /tmp/bootstrap; done
if PGPASSWORD=wrong PGSSLMODE=verify-full psql -X -w -U clarus_admin -d clarus_local -qc 'SELECT 1' 2>/dev/null; then exit 1; fi
FIXTURE
printf 'DB_PASSWORD=%s\nDJANGO_SECRET_KEY=%s\n' "$(cat "$tmp/owner.password")" "$(openssl rand -hex 32)" > "$tmp/migrate.env"
docker run --rm --network "$net" --env-file "$tmp/migrate.env" -e CLARUS_PROCESS_ROLE=migrate -e DB_HOST=db -e DB_USER=clarus_owner -e DB_NAME=clarus_local -e DB_PORT=5432 -e PGSSLMODE=verify-full -e PGSSLROOTCERT=/ca.pem -v "$tmp/ca.pem:/ca.pem:ro" "${1:?supply local application image}" python manage.py migrate --noinput >/dev/null
for flags in '' 'verify_only=1'; do
  args=()
  if [[ -n $flags ]]; then args=(-v "$flags"); fi
  docker exec "$name" env PGPASSFILE=/tmp/lab.pgpass PGSSLMODE=verify-full PGSSLROOTCERT=/tmp/ca.pem psql -U clarus_owner -d clarus_local -h db -X "${args[@]}" -q -f /tmp/grants.sql
done
# The S3 fixture is separate from the application image and private to this network.
bash tools/ci/ops-moto.sh "$tmp/moto-build" "$net-moto:lab"
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=objects.clarus.internal \
  -addext subjectAltName=DNS:objects.clarus.internal -out "$tmp/s3.pem" -keyout "$tmp/s3.key" >/dev/null 2>&1
chmod 444 "$tmp/s3.pem"
docker create --name "$net-s3" --network "$net" --network-alias objects.clarus.internal \
  -e S3_IGNORE_SUBDOMAIN_BUCKETNAME=true "$net-moto:lab" \
  -H 0.0.0.0 -p 443 -c /tmp/s3.pem -k /tmp/s3.key >/dev/null
docker cp "$tmp/s3.pem" "$net-s3:/tmp/s3.pem"
docker cp "$tmp/s3.key" "$net-s3:/tmp/s3.key"
docker start "$net-s3" >/dev/null
python3 tools/ci/ops-lab.py "$tmp" "$net" "$1"
