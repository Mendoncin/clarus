"""Create the fictional institutions once. Finished steps are never repeated.

Every completed step is recorded in a volume that belongs to the demo. A second
run skips recorded steps, so renamed, edited or deleted records stay that way.
"""

import fcntl
import os
import sys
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
from demo_identity import (  # noqa: E402
    MISMATCH,
    STATE,
    StateMismatch,
    read_journal,
    write_journal,
)
from django.core.files.uploadedfile import SimpleUploadedFile  # noqa: E402
from django.db import InterfaceError, OperationalError, connection, transaction  # noqa: E402
from django.urls import resolve  # noqa: E402
from rest_framework.test import APIRequestFactory, force_authenticate  # noqa: E402

DOCUMENTS = Path(__file__).with_name("documents")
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
        self.installation = current_installation()
        self.steps = read_journal(STATE, self.installation, settings.SECRET_KEY)

    def once(self, key, create):
        self.require_lock()
        if key not in self.steps:
            self.steps[key] = create()
            self.require_lock()
            write_journal(STATE, self.installation, self.steps, settings.SECRET_KEY)
            print(f"criado: {key}", flush=True)
        return self.steps[key]


def current_installation():
    installation = os.environ.get("DEMO_INSTALLATION_ID", "")
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT shobj_description(oid, 'pg_database') FROM pg_database "
            "WHERE datname = current_database()"
        )
        if not installation or cursor.fetchone() != (f"clarus-demo:{installation}",):
            raise StateMismatch(MISMATCH)
    return installation


def initialize(mode):
    installation = current_installation()
    if STATE.exists() or STATE.is_symlink():
        if mode != "--adopt":
            read_journal(STATE, installation, settings.SECRET_KEY)
            return
        steps = read_journal(STATE, installation, settings.SECRET_KEY, legacy=True)
    else:
        if mode == "--adopt":
            raise StateMismatch(MISMATCH)
        steps = {}
    write_journal(STATE, installation, steps, settings.SECRET_KEY)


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
    fd = os.open(
        STATE.with_suffix(".lock"), os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600
    )
    with os.fdopen(fd, "a") as journal_lock:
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
        raise StateMismatch(MISMATCH)


def create_user(email, variable, **fields):
    """An existing account keeps its password, role and state."""
    if not User.objects.filter(email=email).exists():
        User.objects.create_user(email, os.environ[variable], **fields)
    return {"email": email}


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


def authenticated_request(user, method, path, data=None):
    """Dispatch the existing view in-process, with no credential to persist."""
    factory = APIRequestFactory()
    request = getattr(factory, method)(path, data, HTTP_HOST="localhost")
    if user.is_active:
        force_authenticate(request, user=user)
    view = resolve(path)
    return view.func(request, *view.args, **view.kwargs)


def create_document(admin, institution, assistant, path, name):
    document, _ = Document.objects.get_or_create(
        institution=institution, assistant_id=assistant["id"], name=name
    )
    response = authenticated_request(
        admin,
        "post",
        f"/api/documents/{document.pk}/file/",
        {
            "file": SimpleUploadedFile(
                path.name, path.read_bytes(), content_type="text/plain"
            )
        },
    )
    # An interrupted run may have attached the file before advancing the journal.
    if response.status_code != 201 and not (
        response.status_code == 409 and hasattr(document, "file")
    ):
        raise RuntimeError(f"Envio de {path.name} retornou {response.status_code}.")
    return {"id": document.pk}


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
        assistant = state.once(
            f"{key}/assistant",
            lambda: create_assistant(institution, data["assistant"]),
        )
        for filename, name in data["documents"].items():
            state.once(
                f"{key}/{filename}",
                lambda: create_document(
                    admin, institution, assistant, DOCUMENTS / key / filename, name
                ),
            )
    print("Dados fictícios prontos.")


def main(mode=None):
    try:
        with exclusive_bootstrap() as require_lock:
            if mode in ("--initialize", "--adopt"):
                initialize(mode)
            else:
                seed(require_lock)
    except (StateMismatch, OSError):
        raise SystemExit(MISMATCH) from None
    except (OperationalError, InterfaceError):
        raise SystemExit(
            "Bootstrap interrompido: sessão PostgreSQL indisponível."
        ) from None


if __name__ == "__main__":
    main(*sys.argv[1:])
