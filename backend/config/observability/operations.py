"""Small monotonic stage timer. No registry, storage or domain dependencies."""

import time
from contextlib import contextmanager

from .events import elapsed


def retry_pending(task_name):
    from celery import current_task

    from config.jobs import RETRY_POLICY

    from .events import context

    if context().get("task_name") != task_name:
        return False
    task = current_task._get_current_object()
    maximum = (
        task.max_retries
        if task is not None and task.name == task_name
        else RETRY_POLICY["max_retries"]
    )
    return maximum is None or context().get("attempt", 1) <= maximum


class Stages:
    def __init__(self):
        self.started = time.monotonic()
        self.current = "claim"
        self.durations = {}

    @contextmanager
    def stage(self, name):
        self.current = name
        start = time.monotonic()
        try:
            yield
        finally:
            self.durations[name] = self.durations.get(name, 0) + elapsed(start)

    def fields(self):
        return {
            "duration_ms": elapsed(self.started),
            "stage_durations_ms": self.durations,
        }
