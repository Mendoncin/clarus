"""Check a freshly created demonstration. It adds no documents or conversations."""

import json
import time
from pathlib import Path
from urllib.parse import urlsplit

# Importing bootstrap checks the settings module and runs django.setup().
from bootstrap import DEMO, OPERATOR, STATE, api_token

# isort: split

from apps.accounts.models import User  # noqa: E402
from apps.assistants.models import Assistant  # noqa: E402
from apps.documents.models import Chunk, Document  # noqa: E402
from apps.documents.rag import ANSWERED, answer_question  # noqa: E402
from demo_http import expect, request  # noqa: E402
from django.conf import settings  # noqa: E402
from synthetic_provider import LABEL  # noqa: E402

QUESTIONS = json.loads(Path(__file__).with_name("calibration.json").read_text())
failures = []


def check(name, passed, detail=""):
    print(("ok    " if passed else "FALHA ") + name + (f" {detail}" if detail else ""))
    if not passed:
        failures.append(name)


def wait_for_documents(ids):
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        ready = Document.objects.filter(pk__in=ids, status="ready", index_status="done")
        if ready.count() == len(ids):
            return True
        time.sleep(0.5)
    return False


def right_answer(result, name, excerpt):
    return (
        result.status == ANSWERED
        and result.sources[0].document_name == name
        and result.answer.startswith(LABEL)
        and excerpt in result.answer
    )


def fallback(result):
    return result.status != ANSWERED and not result.sources


def calibration(key, assistant):
    data = QUESTIONS[key]

    def ask(question):
        return answer_question(assistant=assistant, question=question)

    for question, name, excerpt in data["answered"]:
        check(
            f"{key} relevante: {question}", right_answer(ask(question), name, excerpt)
        )
    for kind in ("absent", "other_institution"):
        for question in data[kind]:
            check(f"{key} {kind}: {question}", fallback(ask(question)))
    upload = QUESTIONS["upload"][key]
    sent = Chunk.objects.filter(
        document__assistant=assistant, document__name=upload["name"]
    ).exists()
    result = ask(upload["question"])
    check(
        f"{key} documento de upload {'respondido' if sent else 'ainda ausente'}",
        right_answer(result, upload["name"], upload["expected"])
        if sent
        else fallback(result),
    )
    holdout = data["holdout"]
    for question in holdout["absent"]:
        check(f"{key} holdout ausente: {question}", fallback(ask(question)))
    missed = [q for q, n, e in holdout["answered"] if not right_answer(ask(q), n, e)]
    print(
        f"medida {key} holdout relevante: {len(holdout['answered']) - len(missed)}"
        f"/{len(holdout['answered'])} {missed or ''}"
    )


def isolation(state, key, other):
    def ids(tenant, kind):
        names = ["assistant"] if kind == "assistants" else DEMO[tenant]["documents"]
        return {state[f"{tenant}/{name}"]["id"] for name in names}

    for role in ("admin", "member"):
        user = User.objects.get(email=f"{role}@{key}.example")
        with api_token(user) as token:
            for kind in ("assistants", "documents"):
                rows = expect(200, "GET", f"/api/{kind}/", token=token)["results"]
                listed = {row["id"] for row in rows}
                check(
                    f"{key}/{role} lista só {kind} próprios",
                    ids(key, kind) <= listed and not ids(other, kind) & listed,
                )
                foreign = min(ids(other, kind))
                for method in ("GET", "PATCH", "DELETE"):
                    status, _ = request(
                        method,
                        f"/api/{kind}/{foreign}/",
                        token=token,
                        body={} if method == "PATCH" else None,
                    )
                    wanted = 403 if role == "member" and method != "GET" else 404
                    check(
                        f"{key}/{role} {method} {kind} alheio", status == wanted, status
                    )
            foreign = min(ids(other, "documents"))
            status, _ = request("GET", f"/api/documents/{foreign}/file/", token=token)
            check(f"{key}/{role} download alheio", status == 404, status)
            status, _ = request("GET", "/api/institution/summary/", token=token)
            check(
                f"{key}/{role} resumo institucional",
                status == (200 if role == "admin" else 403),
                status,
            )
            if role == "admin":
                metrics = expect(
                    200, "GET", "/api/institution/analytics/cohorts/", token=token
                )
                text = json.dumps(metrics)
                check(
                    f"{key} Analytics segue bloqueado",
                    '"interval"' not in text and '"estimate"' not in text,
                )


def http_policy(state):
    for path, kind in {
        "/static/web/js/main.js": b"import",
        "/static/web/chat.css": b"{",
        "/static/web/js/panel/main.js": b"import",
        "/static/widget/loader.js": b"currentScript",
        "/static/admin/css/base.css": b"{",
    }.items():
        status, body = request("GET", path)
        check(f"estático {path}", status == 200 and kind in body, status)
    for path in ("/static/../config/urls.py", "/media/", "/static/ausente.js"):
        check(f"negado {path}", request("GET", path)[0] == 404)
    api_port = urlsplit(settings.ORIGIN).port
    for host in (f"127.0.0.1:{api_port}", "clarus.example.com", "api:8000"):
        status, report = request("GET", "/login/", host=host)
        check(f"Host {host} recusado", status == 400)
        check(
            f"Host {host} com relatório técnico restrito",
            isinstance(report, bytes)
            and "Requisição inválida na demonstração.".encode() in report
            and not any(
                value.encode() in report
                for value in (
                    urlsplit(settings.CELERY_BROKER_URL).password,
                    urlsplit(settings.CACHES["default"]["LOCATION"]).password,
                    settings.SECRET_KEY,
                    settings.DATABASES["default"]["PASSWORD"],
                )
                if value
            ),
        )
    check("API anônima recusada", request("GET", "/api/documents/")[0] == 401)
    check("IA real ausente", settings.OPENAI_API_KEY == "clarus-demo-synthetic-only")
    check("verify e worker sem DEBUG", settings.DEBUG is False)
    for key in DEMO:
        public_id = state[f"{key}/assistant"]["public_id"]
        check(
            f"{key} Widget publicado", request("GET", f"/widget/{public_id}/")[0] == 200
        )


def main():
    state = json.loads(STATE.read_text())
    documents = [
        state[f"{k}/{name}"]["id"] for k in DEMO for name in DEMO[k]["documents"]
    ]
    check("seis documentos prontos e indexados", wait_for_documents(documents))
    check(
        "operador sem instituição", User.objects.get(email=OPERATOR).institution is None
    )
    http_policy(state)
    for key, other in (("universidade", "empresa"), ("empresa", "universidade")):
        calibration(key, Assistant.objects.get(pk=state[f"{key}/assistant"]["id"]))
        isolation(state, key, other)
    print(f"\n{len(failures)} falha(s).")
    raise SystemExit(bool(failures))


if __name__ == "__main__":
    main()
