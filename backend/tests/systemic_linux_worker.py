"""Real prefork entry; every fork inherits the SDK fake and network guard."""

import json
import os

from .systemic_provider import install
from .systemic_support import configure, preflight, publish_ready

m = configure("/run/bk023/manifest.json")
install(m)
preflight()
descriptor = os.open(
    "/run/bk023/worker.log", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600
)
os.dup2(descriptor, 1)
os.dup2(descriptor, 2)
os.close(descriptor)
if os.getpgrp() != os.getpid():
    os.setsid()
assert os.getpgrp() == os.getpid(), "worker must own its process group"

import django  # noqa: E402

django.setup()

from celery import signals  # noqa: E402
from config.celery import app  # noqa: E402

from .systemic_linux_support import process_identity  # noqa: E402


@signals.worker_ready.connect(weak=False)
def ready(sender=None, **kwargs):
    module = type(sender.pool).__module__
    assert module == "celery.concurrency.prefork", module
    publish_ready(
        f"/run/bk023/ready-{os.getpid()}.json",
        {
            "identity": process_identity(os.getpid()),
            "pool": module,
            "acks_late": app.conf.task_acks_late,
            "acks_on_failure_or_timeout": app.conf.task_acks_on_failure_or_timeout,
            "reject_on_worker_lost": app.conf.task_reject_on_worker_lost,
            "visibility_timeout": app.conf.broker_transport_options[
                "visibility_timeout"
            ],
        },
    )


@signals.after_task_publish.connect(weak=False)
def published(sender=None, headers=None, **kwargs):
    with open("/run/bk023/publications.jsonl", "a") as stream:
        stream.write(
            json.dumps(
                {"task": sender, "id": headers["id"], "retries": headers["retries"]}
            )
            + "\n"
        )


if __name__ == "__main__":
    app.worker_main(
        [
            "worker",
            "-P",
            "prefork",
            "-c",
            "1",
            "-Q",
            m["queue"],
            "--without-gossip",
            "--without-mingle",
            "--without-heartbeat",
            "--loglevel",
            "INFO",
        ]
    )
