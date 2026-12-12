"""Create the fictional institutions once. Finished steps are never repeated.

Every completed step is recorded in a volume that belongs to the demo. A second
run skips recorded steps, so renamed, edited or deleted records stay that way.
"""

import fcntl
import json
import os
import time
from contextlib import contextmanager
from pathlib import Path

import django
from django.conf import settings

if os.environ.get("DJANGO_SETTINGS_MODULE") != "demo_settings":
    raise SystemExit("Bootstrap recusado: use somente compose.demo.yaml.")
django.setup()

from apps.accounts.models import User  # noqa: E402
from apps.assistants.models import Assistant  # noqa: E402
from apps.documents.models import Document  # noqa: E402
from apps.institutions.models import Institution  # noqa: E402
from demo_http import request  # noqa: E402
from django.db import InterfaceError, OperationalError, connection, transaction  # noqa: E402
from rest_framework.authtoken.models import Token  # noqa: E402

DOCUMENTS = Path(__file__).with_name("documents")
STATE = Path("/state/demo-state.json")
LOCK_KEY = (0x434C4152, 0x44454D4F)  # CLAR/DEMO, scoped by PostgreSQL to this database.
LOCK_SECONDS = 45
OPERATOR = "operador@demo.example"
DEMO = {
    "universidade": {
        "name": "Universidade Aurora (fictícia)",
        "assistant": {
            "name": "Assistente Acadêmico",
            "description": "Matrícula, calendário e regulamento. Dados fictícios.",
            "widget_primary_color": "#1F4E79",
            "widget_greeting": "Olá! Pergunte sobre matrícula, aulas ou provas.",
        },
        "documents": {
            "matricula.txt": "Guia de matrícula",
            "calendario.txt": "Calendário acadêmico",
            "regulamento.txt": "Regulamento dos estudantes",
        },
    },
    "empresa": {
        "name": "Empresa Horizonte (fictícia)",
        "assistant": {
            "name": "Assistente de RH",
            "description": "Benefícios, férias e políticas internas. Dados fictícios.",
            "widget_primary_color": "#7A3E12",
            "widget_greeting": "Olá! Pergunte sobre férias, benefícios ou reembolso.",
        },
        "documents": {
            "beneficios.txt": "Guia de benefícios",
            "ferias.txt": "Política de férias",
            "politicas.txt": "Políticas internas",
        },
    },
}


class State:
    def __init__(self, require_lock):
        self.require_lock = require_lock
        self.steps = json.loads(STATE.read_text()) if STATE.exists() else {}

    def once(self, key, create):
        self.require_lock()
        if key not in self.steps:
            self.steps[key] = create()
            self.require_lock()
            temporary = STATE.with_suffix(".new")
            temporary.write_text(json.dumps(self.steps, indent=1))
            temporary.replace(STATE)
            print(f"criado: {key}")
        return self.steps[key]


@contextmanager
def exclusive_bootstrap():
    with connection.cursor() as cursor:
        cursor.execute("SELECT current_user, current_database(), pg_backend_pid()")
        user, database, pid = cursor.fetchone()
        if (user, database) != ("clarus_app", "clarus_local"):
            raise SystemExit("Bootstrap recusado: banco inesperado.")
    session = connection.connection

    def require_lock():
        if connection.connection is not session:
            raise SystemExit("Bootstrap interrompido: sessão PostgreSQL perdida.")
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_backend_pid()")
            if cursor.fetchone() != (pid,) or connection.connection is not session:
                raise SystemExit("Bootstrap interrompido: sessão PostgreSQL alterada.")

    deadline = time.monotonic() + LOCK_SECONDS
    # The journal lives outside PostgreSQL. Keep a lock on its local volume as
    # well, so a client that loses its DB session cannot race its successor's write.
    with STATE.with_suffix(".lock").open("a") as journal_lock:
        while True:
            try:
                fcntl.flock(journal_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                pass
            else:
                require_lock()
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_try_advisory_lock(%s, %s)", LOCK_KEY)
                    if cursor.fetchone()[0]:
                        break
                fcntl.flock(journal_lock, fcntl.LOCK_UN)
            if time.monotonic() >= deadline:
                raise SystemExit(
                    "Bootstrap ocupado: tente novamente após a execução atual."
                )
            time.sleep(0.2)
        try:
            yield require_lock
        finally:
            # Closing the pinned session releases the advisory lock on every
            # exit; the OS releases the journal lock when this descriptor closes.
            connection.close()


def check_target(state):
    """Refuse a database that holds anything this demonstration did not create."""
    # The first recorded step creates no institution, so an interrupted run still
    # has its state. Institutions without state mean lost state or a foreign database.
    if not state.steps and Institution.objects.exists():
        raise SystemExit("Bootstrap recusado: há dados, mas não há estado da demo.")


def create_user(email, variable, **fields):
    """An existing account keeps its password, role and state."""
    if not User.objects.filter(email=email).exists():
        User.objects.create_user(email, os.environ[variable], **fields)
    return {"email": email}


@contextmanager
def api_token(user):
    """Use a token for this run and remove it only if this run created it."""
    token, created = Token.objects.get_or_create(user=user)
    try:
        yield token.key
    finally:
        if created:
            token.delete()


def create_assistant(institution, data):
    # Use the lock-holding session for rows that have no uniqueness constraint
    # on their seed names. An independent HTTP request could outlive SIGKILL.
    item, _ = Assistant.objects.get_or_create(
        institution=institution,
        name=data["name"],
        defaults=data
        | {
            "widget_enabled": True,
            "widget_allowed_origins": [settings.HOST_PAGE_ORIGIN],
        },
    )
    return {"id": item.pk, "public_id": str(item.public_id)}


def create_document(token, institution, assistant, path, name):
    document, _ = Document.objects.get_or_create(
        institution=institution, assistant_id=assistant["id"], name=name
    )
    document_id = document.pk
    # 409 means an interrupted run had already attached the file.
    status, _ = request(
        "POST",
        f"/api/documents/{document_id}/file/",
        token=token,
        file=(path.name, path.read_bytes()),
    )
    if status not in (201, 409):
        raise RuntimeError(f"Envio de {path.name} retornou {status}.")
    return {"id": document_id}


def seed(require_lock):
    state = State(require_lock)
    check_target(state)
    state.once(
        "operator",
        lambda: create_user(
            OPERATOR, "DEMO_OPERATOR_PASSWORD", is_staff=True, is_superuser=True
        ),
    )
    for key, data in DEMO.items():

        def institution_step():
            with transaction.atomic():
                item, _ = Institution.objects.get_or_create(
                    slug=f"demo-{key}", defaults={"name": data["name"]}
                )
            return {"id": item.pk}

        institution = Institution.objects.get(
            pk=state.once(f"{key}/institution", institution_step)["id"]
        )
        for role in ("admin", "member"):
            state.once(
                f"{key}/{role}",
                lambda: create_user(
                    f"{role}@{key}.example",
                    f"DEMO_{key}_{role}_PASSWORD".upper(),
                    institution=institution,
                    role=role,
                ),
            )
        pending = {
            f"{key}/{name}" for name in ("assistant", *data["documents"])
        } - state.steps.keys()
        if not pending:
            continue
        admin = User.objects.get(email=f"admin@{key}.example")
        with api_token(admin) as token:
            assistant = state.once(
                f"{key}/assistant",
                lambda: create_assistant(institution, data["assistant"]),
            )
            for filename, name in data["documents"].items():
                state.once(
                    f"{key}/{filename}",
                    lambda: create_document(
                        token, institution, assistant, DOCUMENTS / key / filename, name
                    ),
                )
    print("Dados fictícios prontos.")


def main():
    try:
        with exclusive_bootstrap() as require_lock:
            seed(require_lock)
    except (OperationalError, InterfaceError):
        raise SystemExit(
            "Bootstrap interrompido: sessão PostgreSQL indisponível."
        ) from None


if __name__ == "__main__":
    main()
