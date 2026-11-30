"""X-01 test process. The real domain tasks run; only the provider is fake."""

import os
from types import SimpleNamespace

import django
import httpx2
import openai
from celery import Celery

MARKER = "BK022_PRIVATE_X01_SENTINEL"


class FakeOpenAI:
    def __init__(self, **kwargs):
        self.embeddings = self
        self.calls = 0

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def create(self, *, input, **kwargs):
        self.calls += 1
        if self.calls == 2:
            request = httpx2.Request("POST", "https://provider.invalid/embeddings")
            response = httpx2.Response(
                429, request=request, headers={"x-request-id": "req_x01_rate"}
            )
            raise openai.RateLimitError(
                MARKER, response=response, body={"error": {"message": MARKER}}
            )
        return SimpleNamespace(
            data=[
                SimpleNamespace(index=index, embedding=[1.0] * 1536)
                for index in range(len(input))
            ],
            usage=SimpleNamespace(prompt_tokens=17, total_tokens=17),
            _request_id="req_x01_success",
        )


# No real SDK client or external connection is ever constructed in this process.
openai.OpenAI = FakeOpenAI
django.setup()
app = Celery("bk022-x01-worker")
app.config_from_object("django.conf:settings", namespace="CELERY")
queue = os.environ["CLARUS_BK022_QUEUE"]
app.conf.update(
    CELERY_BROKER_URL=os.environ["CLARUS_INTEGRATION_BROKER_URL"],
    CELERY_TASK_ALWAYS_EAGER=False,
    CELERY_TASK_DEFAULT_QUEUE=queue,
    CELERY_TASK_DEFAULT_EXCHANGE=queue,
    CELERY_TASK_DEFAULT_ROUTING_KEY=queue,
    CELERY_WORKER_ENABLE_REMOTE_CONTROL=False,
)
app.autodiscover_tasks()
