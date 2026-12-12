#!/usr/bin/env bash
# Start and stop the local demonstration. Usage: deploy/demo/demo.sh up|down|status|verify
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
umask 077
home="${CLARUS_DEMO_HOME:-${XDG_STATE_HOME:-$HOME/.local/state}/clarus-demo}"
unset COMPOSE_PROFILES COMPOSE_FILE COMPOSE_PROJECT_NAME

compose() {
    docker compose --env-file "$home/demo.env" -p clarus-demo -f compose.demo.yaml "$@"
}

create_credentials() {
    case "$(realpath -m "$home")/" in
        "$PWD"/*) echo "As credenciais precisam ficar fora do repositório." >&2; exit 1 ;;
    esac
    [[ ! -f "$home/demo.env" ]] || return 0
    local volumes
    volumes="$(docker volume ls --quiet --filter label=com.docker.compose.project=clarus-demo)"
    if [[ -n "$volumes" ]]; then
        echo "Os volumes da demo existem, mas $home/demo.env não. Restaure esse arquivo." >&2
        exit 1
    fi
    mkdir -p "$home"
    chmod 700 "$home"
    python3 - "$home" <<'PY'
import secrets
import sys
from pathlib import Path

home = Path(sys.argv[1])
services = ["SECRET_KEY", "DB_ADMIN_PASSWORD", "OWNER_PASSWORD", "APP_PASSWORD",
            "BROKER_PASSWORD", "CACHE_PASSWORD"]
accounts = {
    "OPERATOR": ("operador@demo.example", "Django Admin, http://localhost:18080/admin/"),
    "UNIVERSIDADE_ADMIN": ("admin@universidade.example", "Universidade, administração"),
    "UNIVERSIDADE_MEMBER": ("member@universidade.example", "Universidade, membro"),
    "EMPRESA_ADMIN": ("admin@empresa.example", "Empresa, administração"),
    "EMPRESA_MEMBER": ("member@empresa.example", "Empresa, membro"),
}
passwords = {name: secrets.token_hex(10) for name in accounts}
lines = [f"DEMO_{name}={secrets.token_hex(32)}" for name in services]
lines += [f"DEMO_{name}_PASSWORD={value}" for name, value in passwords.items()]
table = [f"{role}\n  e-mail: {email}\n  senha:  {passwords[name]}\n"
         for name, (email, role) in accounts.items()]
(home / "credentials.txt").write_text(
    "Senhas iniciais da demonstração local do Clarus.\n\n" + "\n".join(table))
# Written last: its presence means that generation finished.
(home / "demo.env").write_text("\n".join(lines) + "\n")
PY
}

up() {
    create_credentials
    DEMO_VCS_REF="$(git rev-parse HEAD)"
    [[ -z "$(git status --porcelain)" ]] || DEMO_VCS_REF+="-dirty"
    export DEMO_VCS_REF
    compose build api
    # Old processes must not run against a schema that is being migrated.
    compose stop ingress api worker reconciler
    compose up -d --wait postgres broker cache
    compose run --rm -T migrate
    compose run --rm -T grants
    compose run --rm -T --no-deps state-owner
    compose up -d --wait api worker reconciler
    compose exec -T api python manage.py readiness
    compose run --rm -T bootstrap
    compose up -d --wait host-page ingress
    cat <<EOF

Clarus:            http://localhost:18080/login/
Django Admin:      http://localhost:18080/admin/
Sites com Widget:  http://localhost:18081/
Credenciais:       $home/credentials.txt

Use "localhost" no navegador. O endereço 127.0.0.1 é recusado.
EOF
}

case "${1:-}" in
    up) up ;;
    down) compose down ;;
    status) compose ps --all ;;
    verify) compose run --rm -T verify ;;
    *) echo "Uso: deploy/demo/demo.sh up|down|status|verify" >&2; exit 2 ;;
esac
