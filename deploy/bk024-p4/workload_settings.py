"""Disposable worker settings for synthetic delays and retry injection."""

import json
import os
import time
from pathlib import Path

import openai
from celery import current_task
from httpx2 import Request
from local_settings import *  # noqa: F403
from local_settings import LocalOpenAI

VISIBILITY_SECONDS = int(os.environ.get("CLARUS_P4_TEST_VISIBILITY", "3600"))
CELERY_BROKER_TRANSPORT_OPTIONS = {
    **CELERY_BROKER_TRANSPORT_OPTIONS,  # noqa: F405
    "visibility_timeout": VISIBILITY_SECONDS,
}
TIMING = Path("/run/p4-timing")


class TimedOpenAI(LocalOpenAI):
    @staticmethod
    def embed(*, input, dimensions, **kwargs):
        label = input[0].split(maxsplit=1)[0]
        if label in {"P4-TERM", "P4-KILL", "P4-RETRY", "P4-LONG"}:
            started = TIMING / f"{label}.started"
            request = current_task.request
            metadata = json.dumps(
                {
                    "timestamp": time.time(),
                    "task_id": request.id,
                    "task_retries": request.retries,
                    "redelivered": request.delivery_info.get("redelivered", False),
                }
            )
            try:
                with started.open("x") as marker:
                    marker.write(metadata)
            except FileExistsError:
                (TIMING / f"{label}.resumed").write_text(metadata)
            else:
                if label == "P4-RETRY":
                    raise openai.APIConnectionError(
                        request=Request("POST", "https://synthetic.invalid")
                    )
                if label == "P4-LONG":
                    time.sleep(5)
                else:
                    deadline = time.monotonic() + 55
                    while not (TIMING / f"{label}.release").exists():
                        if time.monotonic() > deadline:
                            raise TimeoutError("P4 synthetic release barrier")
                        time.sleep(0.05)
        return LocalOpenAI.embed(input=input, dimensions=dimensions, **kwargs)


openai.OpenAI = TimedOpenAI
