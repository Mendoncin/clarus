"""Execute directly: protections precede Django AND Celery imports."""

import os
from pathlib import Path

from .systemic_provider import install
from .systemic_support import manifest, preflight, publish_ready

m = manifest()
if os.environ.get("BK023_P2_PORT"):
    from .systemic_provider import allow_test_port

    allow_test_port(int(os.environ["BK023_P2_PORT"]))
install(m)
preflight()

import django  # noqa: E402

django.setup()

from celery import Celery, signals  # noqa: E402

app = Celery("bk023-worker")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
if os.environ.get("BK023_P2"):
    from .systemic_p2_support import install_worker

    install_worker(app)


@signals.worker_ready.connect
def ready(**kwargs):
    publish_ready(
        Path(m["root"]) / f"worker-{os.environ['BK023_QUEUE']}-{os.getpid()}.ready",
        {"pid": os.getpid(), "queue": os.environ["BK023_QUEUE"]},
    )


if __name__ == "__main__":
    app.worker_main(
        [
            "worker",
            "-P",
            "solo",
            "-Q",
            os.environ["BK023_QUEUE"],
            "--without-gossip",
            "--without-mingle",
            "--without-heartbeat",
            "--loglevel",
            "INFO",
        ]
    )
