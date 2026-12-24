"""Disposable localhost-only BK-018 browser fixture; never imported by the app.

Use DB_* pointing exclusively to the isolated PostgreSQL/pgvector instance.
Invitation inspection/shutdown routes exist only in this test process.
"""

import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings.test"


def main():
    import tempfile
    from datetime import UTC, datetime, timedelta
    from threading import Thread
    from wsgiref.simple_server import WSGIRequestHandler, make_server

    import django

    django.setup()
    import config.urls
    import openai
    from apps.accounts.invitation_logging import INVITATION_PATH
    from apps.accounts.models import User
    from apps.assistants.models import Assistant
    from apps.conversations import turns
    from apps.conversations.models import Conversation, Feedback, Message
    from apps.documents.models import Document, DocumentFile
    from apps.documents.rag import INSUFFICIENT_CONTEXT_ANSWER, RAGResult
    from apps.documents.tasks import process_document
    from apps.institutions.models import Institution
    from django.conf import settings
    from django.contrib.staticfiles.handlers import StaticFilesHandler
    from django.core import mail
    from django.core.cache import cache
    from django.core.files.base import ContentFile
    from django.core.handlers.wsgi import WSGIHandler
    from django.db import connection
    from django.http import JsonResponse
    from django.test.utils import setup_databases, teardown_databases
    from django.urls import clear_url_caches, path
    from django.utils import timezone
    from django.views.decorators.csrf import csrf_exempt
    from rest_framework.test import APIClient

    from tests.panel_fixture_calendar import eligible_feedback_month

    def forbidden(*args, **kwargs):
        raise AssertionError("Real OpenAI clients forbidden in panel smoke tests")

    openai.OpenAI.__init__ = forbidden
    openai.AsyncOpenAI.__init__ = forbidden
    # The publication boundary reads None as unconfirmed (503). A simulated
    # success must return a result, as Celery's delay does.
    process_document.delay = lambda *args, **kwargs: object()
    turns.answer_question = lambda **kwargs: RAGResult(
        "insufficient_context", INSUFFICIENT_CONTEXT_ANSWER, (), None, None
    )
    settings.OPENAI_API_KEY = ""
    settings.DEBUG = True
    settings.ALLOWED_HOSTS = ["localhost", "127.0.0.1"]
    settings.CLARUS_PUBLIC_BASE_URL = "http://127.0.0.1:8098"
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
    name = "test_clarus_panel_browser"
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1 FROM pg_database WHERE datname=%s", [name])
        if cursor.fetchone():
            raise RuntimeError("Panel smoke database exists; refusing to overwrite it.")
    settings.DATABASES["default"].setdefault("TEST", {})["NAME"] = name
    original = setup_databases(verbosity=0, interactive=False)
    server = None
    try:
        with tempfile.TemporaryDirectory(prefix="clarus-panel-media-") as media:
            settings.MEDIA_ROOT = media
            for slug in ("panel-a", "panel-b"):
                institution = Institution.objects.create(name=slug, slug=slug)
                admin = User.objects.create_user(
                    f"{slug}@example.com",
                    "Panel browser password 731!",
                    institution=institution,
                    role="admin",
                )
                member = User.objects.create_user(
                    f"member-{slug}@example.com",
                    "Panel browser password 731!",
                    institution=institution,
                    role="member",
                )
                assistant = Assistant.objects.create(
                    institution=institution,
                    name=f"Assistente {slug}",
                    system_prompt="PRIVATE PROMPT",
                )
                conversation = Conversation.objects.create(
                    institution=institution, assistant=assistant, user=member
                )
                message = Message.objects.create(
                    conversation=conversation,
                    role="assistant",
                    content="PRIVATE TRANSCRIPT MUST NOT APPEAR",
                )
                Feedback.objects.create(
                    institution=institution,
                    message=message,
                    rating="positive",
                    comment="<script>literal feedback</script>",
                )
                turns.ask(
                    user=member,
                    conversation_id=conversation.pk,
                    question="CPF 123... PRIVATE QUESTION",
                )
                if slug == "panel-a":
                    empty_assistant = Assistant.objects.create(
                        institution=institution, name="Sem avaliações <img src=x>"
                    )
                    for rating, age in (("negative", 0), ("positive", 20)):
                        extra = Message.objects.create(
                            conversation=conversation,
                            role="assistant",
                            content="PRIVATE ANALYTICS ANSWER",
                        )
                        evaluation = Feedback.objects.create(
                            institution=institution,
                            message=extra,
                            rating=rating,
                            comment="Analytics fixture",
                        )
                        Feedback.objects.filter(pk=evaluation.pk).update(
                            created_at=timezone.now() - timedelta(days=age)
                        )
                    ready = Document.objects.create(
                        institution=institution,
                        assistant=assistant,
                        name="Pronto sem chunks",
                        status="ready",
                        processed_text="Safe test text",
                    )
                    attached = DocumentFile(
                        document=ready,
                        original_name="ready.txt",
                        content_type="text/plain",
                        size=14,
                    )
                    attached.file.save("ready.txt", ContentFile(b"Safe test text"))
                    primary_ids = {
                        "admin": admin.pk,
                        "member": member.pk,
                        "assistant": assistant.pk,
                        "empty_assistant": empty_assistant.pk,
                        "document": ready.pk,
                    }

            # One captured UTC instant, with explicit verification against both
            # real APIs. No server clock override or month forced into the UI.
            probe = APIClient(HTTP_HOST="127.0.0.1")
            probe.force_authenticate(User.objects.get(pk=primary_ids["admin"]))
            for _ in range(2):
                calendar_instant = timezone.now()
                month = eligible_feedback_month(
                    calendar_instant, first_month=settings.CLARUS_ANALYTICS_FIRST_MONTH
                )
                Feedback.objects.update(
                    created_at=datetime(month.year, month.month, 15, tzinfo=UTC)
                )
                v4 = probe.get("/api/institution/analytics/")
                v5 = probe.get("/api/institution/analytics/cohorts/")
                # If initialization straddled the eligibility boundary, prepare
                # the fixture again using the new instant, never alter the clock.
                if month == eligible_feedback_month(
                    timezone.now(), first_month=settings.CLARUS_ANALYTICS_FIRST_MONTH
                ):
                    break
            assert v4.status_code == v5.status_code == 200
            assert v4.data["available_months"][0] == month.strftime("%Y-%m")
            assert (
                v4.data["month"] == v5.data["cohort_month"] == month.strftime("%Y-%m")
            )
            assert (
                v4.data["quality"]["feedback"]["total"]
                == v5.data["feedback"]["total"]
                == 3
            )

            def fixture(request):
                # Test-only mailbox observation, not an application/admin API.
                invitation = next(
                    (
                        message
                        for message in reversed(getattr(mail, "outbox", []))
                        if message.to == ["browser-created@example.com"]
                    ),
                    None,
                )
                return JsonResponse(
                    {
                        "ids": primary_ids,
                        "analytics_month": month.strftime("%Y-%m"),
                        "calendar_utc_instant": calendar_instant.isoformat(),
                        "invitation": re.search(
                            r"http://[^\s]+", invitation.body
                        ).group()
                        if invitation
                        else None,
                    }
                )

            @csrf_exempt
            def shutdown(request):
                Thread(target=server.shutdown, daemon=True).start()
                return JsonResponse({"stopping": True})

            config.urls.urlpatterns = [
                path("__panel_fixture__/", fixture),
                path("__panel_shutdown__/", shutdown),
            ] + config.urls.urlpatterns
            # The real API calendar probes above may already have populated
            # Django's resolver. Publish the newly registered fixture routes.
            clear_url_caches()
            cache.clear()

            class SafeRequestHandler(WSGIRequestHandler):
                def log_message(self, format, *args):
                    line = INVITATION_PATH.sub(
                        r"\1[redigido]/[redigido]/", format % args
                    )
                    super().log_message("%s", line)

            server = make_server(
                "127.0.0.1",
                8098,
                StaticFilesHandler(WSGIHandler()),
                handler_class=SafeRequestHandler,
            )
            print(
                "Panel browser fixture ready: http://127.0.0.1:8098; isolated PostgreSQL, test mailbox, mocked processing; no OpenAI.",
                flush=True,
            )
            server.serve_forever()
    finally:
        if server:
            server.server_close()
        teardown_databases(original, verbosity=0)


if __name__ == "__main__":
    main()
