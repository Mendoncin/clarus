"""Dedicated subprocess worker for BK-022 broker/correlation proofs (test only)."""

import os

import django
from celery import Celery
from config.observability import events

django.setup()
app = Celery("bk022-subprocess", broker=os.environ["CLARUS_INTEGRATION_BROKER_URL"])
app.conf.update(
    task_ignore_result=True,
    worker_hijack_root_logger=False,
    worker_redirect_stdouts=False,
)


@app.task(bind=True, name="tests.bk022.process_parent", max_retries=3)
def parent(self):
    assert "institution_id" not in events.context()
    if self.request.retries == 0:
        raise self.retry(exc=ValueError("PRIVATE_WORKER_MARKER"), countdown=0)
    child.apply_async(queue=self.request.delivery_info["routing_key"])


@app.task(name="tests.bk022.process_child")
def child():
    assert "institution_id" not in events.context()
