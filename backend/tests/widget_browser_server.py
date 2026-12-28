"""Optional localhost smoke fixture. Uses a dedicated disposable pgvector test DB.

Run with DB_* pointing to an isolated PostgreSQL server, then execute the companion
Node script. No provider is called. This module is never loaded by the application.
"""

import json
import os
import sys
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
if "--systemic-manifest" not in sys.argv:
    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings.test"
    os.environ["OPENAI_API_KEY"] = ""


def main():
    if "--systemic-manifest" in sys.argv:
        # Explicit P3 entry point. The approved runner installs the SDK/network
        # guards before Django; the legacy fixture below is never initialized.
        from tests.run_systemic import main as systemic_main

        index = sys.argv.index("--systemic-manifest")
        manifest_path = sys.argv[index + 1]
        sys.argv = [
            sys.argv[0],
            "--manifest",
            manifest_path,
            "backend/tests/test_systemic_browser.py",
        ]
        raise SystemExit(systemic_main())

    import django

    django.setup()
    from wsgiref.simple_server import make_server

    import openai
    from apps.accounts.models import User
    from apps.assistants.models import Assistant
    from apps.conversations import turns
    from apps.conversations.models import Conversation, Message, WidgetSession
    from apps.institutions.models import Institution
    from django.conf import settings
    from django.contrib.staticfiles.handlers import StaticFilesHandler
    from django.core.cache import cache
    from django.core.handlers.wsgi import WSGIHandler
    from django.db import connection
    from django.test.utils import setup_databases, teardown_databases
    from django.utils import timezone

    def forbidden(*args, **kwargs):
        raise AssertionError("Real OpenAI clients are forbidden in Widget smoke tests")

    openai.OpenAI.__init__ = forbidden
    openai.AsyncOpenAI.__init__ = forbidden
    settings.OPENAI_API_KEY = ""
    settings.DEBUG = True
    settings.ALLOWED_HOSTS = ["localhost", "127.0.0.1"]
    settings.CLARUS_WIDGET_ALLOW_HTTP_LOOPBACK = True
    test_name = "test_clarus_widget_browser"
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1 FROM pg_database WHERE datname = %s", [test_name])
        if cursor.fetchone():
            raise RuntimeError(
                "Smoke DB already exists; refusing to overwrite it. Inspect/clean up your previous smoke run explicitly."
            )
    settings.DATABASES["default"].setdefault("TEST", {})["NAME"] = test_name
    original = setup_databases(verbosity=0, interactive=False)
    servers = []
    host_servers = []
    try:
        institution = Institution.objects.create(
            name="Browser fixture", slug="widget-browser"
        )
        assistant = Assistant.objects.create(
            institution=institution,
            name="Assistente público",
            widget_enabled=True,
            widget_allowed_origins=["http://localhost:8081"],
            widget_primary_color="#ffffff",
            widget_greeting="Olá! <script>literal</script>\nSegunda linha da saudação",
        )
        rag_calls = []

        def answer(**kwargs):
            rag_calls.append(True)
            return SimpleNamespace(
                answer="Resposta de teste fundamentada.",
                sources=[
                    SimpleNamespace(
                        document_id=123,
                        document_name="<img src=x onerror=alert(1)> Manual público",
                        chunk_ids=(456,),
                    )
                ],
            )

        turns.answer_question = answer
        feedback_fixture = None

        snippet = f'<script src="http://localhost:8000/static/widget/loader.js" data-assistant="{assistant.public_id}" async></script>'
        host_html = (
            "<!doctype html><html><head><meta name=viewport content='width=device-width,initial-scale=1'>"
            "<style>*{color:magenta!important;font-size:42px!important}button{display:none!important}"
            "iframe{width:1px;height:1px;border:20px solid red}body{background:#eee}</style></head>"
            "<body><h1>Host agressivo</h1>" + snippet + snippet + "</body></html>"
        ).encode()

        class Host(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(host_html)

            def log_message(self, *args):
                pass

        application = StaticFilesHandler(WSGIHandler())

        def fixture_app(environ, start_response):
            nonlocal feedback_fixture
            if environ["PATH_INFO"] == "/__smoke__/stats/":
                data = {
                    "sessions": WidgetSession.objects.count(),
                    "conversations": Conversation.objects.count(),
                    "messages": Message.objects.count(),
                    "public_id": str(assistant.public_id),
                    "rag_calls": len(rag_calls),
                }
            elif environ["PATH_INFO"] == "/__smoke__/feedback-fixture/":
                Assistant.objects.filter(pk=assistant.pk).update(widget_enabled=True)
                cache.clear()
                if feedback_fixture is None:
                    user = User.objects.create_user(
                        "feedback-browser@example.test",
                        password="smoke-only-password",
                        institution=institution,
                        role="member",
                    )
                    chat = []
                    for index in range(2):
                        conversation = Conversation.objects.create(
                            institution=institution, assistant=assistant, user=user
                        )
                        Message.objects.create(
                            conversation=conversation,
                            role="user",
                            content=f"Pergunta {index}",
                        )
                        message = Message.objects.create(
                            conversation=conversation,
                            role="assistant",
                            content=f"Resposta persistida {index}",
                            sources=[
                                {
                                    "document_id": 123,
                                    "document_name": "Manual",
                                    "chunk_ids": [456],
                                }
                            ],
                        )
                        chat.append(
                            {
                                "conversation": str(conversation.public_id),
                                "message": str(message.public_id),
                            }
                        )
                    feedback_fixture = {
                        "email": user.email,
                        "password": "smoke-only-password",
                        "chat": chat,
                    }
                data = feedback_fixture
            elif environ["PATH_INFO"] == "/__smoke__/shutdown/":
                Thread(target=server.shutdown, daemon=True).start()
                data = {"ok": True}
            elif environ["PATH_INFO"] == "/__smoke__/expire/":
                WidgetSession.objects.update(
                    expires_at=timezone.now() - timedelta(seconds=1)
                )
                data = {"ok": True}
            elif environ["PATH_INFO"] == "/__smoke__/unpublish/":
                Assistant.objects.filter(pk=assistant.pk).update(widget_enabled=False)
                data = {"ok": True}
            elif environ["PATH_INFO"] == "/__smoke__/clear-throttles/":
                cache.clear()
                data = {"ok": True}
            else:
                return application(environ, start_response)
            start_response(
                "200 OK",
                [("Content-Type", "application/json"), ("Cache-Control", "no-store")],
            )
            return [json.dumps(data).encode()]

        for port in (8081, 8082):
            server = ThreadingHTTPServer(("127.0.0.1", port), Host)
            servers.append(server)
            host_servers.append(server)
            Thread(target=server.serve_forever, daemon=True).start()
        server = make_server("127.0.0.1", 8000, fixture_app)
        servers.append(server)
        print(
            "Widget smoke ready: localhost:8000 / localhost:8081 / 127.0.0.1:8082 (mock RAG)",
            flush=True,
        )
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        for server in host_servers:
            server.shutdown()
        for server in servers:
            server.server_close()
        teardown_databases(original, verbosity=0)


if __name__ == "__main__":
    main()
