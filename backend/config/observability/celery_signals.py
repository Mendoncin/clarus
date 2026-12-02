"""Signals never inspect args/kwargs or copy tenant identity into broker headers."""

import time
from datetime import datetime, timezone
from functools import wraps

from celery import signals

from .events import (
    context,
    elapsed,
    emit,
    exception_fields,
    new_id,
    replace_context,
    reset_context,
    valid_id,
)


def safe_signal(function):
    @wraps(function)
    def receive(*args, **kwargs):
        try:
            return function(*args, **kwargs)
        except Exception:
            from .events import degraded

            degraded("emission_failed")

    return receive


@safe_signal
def before_publish(sender=None, headers=None, **kwargs):
    if headers is None:
        return
    ctx = context()
    causal = ctx.get("correlation_id")
    headers.pop("institution_id", None)
    headers.pop("clarus_institution_id", None)
    headers["clarus_correlation_id"] = causal if valid_id(causal) else new_id()
    request_id = ctx.get("request_id")
    headers.pop("clarus_request_id", None)
    if valid_id(request_id):
        headers["clarus_request_id"] = request_id
    headers["clarus_published_at"] = datetime.now(timezone.utc).isoformat()
    request = retry_publication(sender, headers)
    if request is not None:
        request._clarus_retry_publication = "attempted"


def retry_publication(sender, headers):
    """Match an executing task to its own retry, never an arbitrary child job."""
    from celery import current_task

    task = current_task._get_current_object()
    if (
        headers.get("retries", 0) > 0
        and task is not None
        and task.name == sender
        and task.request.id == headers.get("id")
    ):
        return task.request
    return None


@safe_signal
def after_publish(sender=None, headers=None, **kwargs):
    headers = headers or {}
    request = retry_publication(sender, headers)
    diagnostic = {}
    if request is not None:
        request._clarus_retry_publication = "published"
        diagnostic = {
            **getattr(request, "_clarus_retry_context", {}),
            "retry_status": "published",
        }
    emit(
        "task.published",
        component="celery",
        outcome="published",
        task_name=sender,
        task_id=headers.get("id"),
        correlation_id=headers.get("clarus_correlation_id"),
        request_id=headers.get("clarus_request_id"),
        attempt=(headers.get("retries") or 0) + 1,
        **diagnostic,
    )


@safe_signal
def started(sender=None, task_id=None, task=None, **kwargs):
    request = sender.request
    headers = request.headers or {}
    causal = headers.get("clarus_correlation_id")
    propagated = valid_id(causal)
    request._clarus_token = replace_context(
        service="worker",
        task_id=task_id,
        task_name=sender.name,
        attempt=request.retries + 1,
        correlation_id=causal if propagated else new_id(),
        correlation_origin="propagated" if propagated else "task",
        request_id=headers.get("clarus_request_id"),
    )
    request._clarus_start = time.monotonic()
    info = request.delivery_info or {}
    delay = None
    try:
        published = datetime.fromisoformat(headers["clarus_published_at"])
        if (
            published.utcoffset() is not None
            and request.retries == 0
            and not getattr(request, "eta", None)
            and not info.get("redelivered")
        ):
            value = (datetime.now(timezone.utc) - published).total_seconds() * 1000
            if value >= 0:
                delay = value
    except (KeyError, TypeError, ValueError):
        pass
    emit(
        "task.started",
        component="celery",
        outcome="started",
        queue_delay_ms=delay,
        redelivered=info.get("redelivered"),
    )


def duration(sender):
    start = getattr(sender.request, "_clarus_start", None)
    return elapsed(start) if start is not None else None


@safe_signal
def retried(sender=None, reason=None, **kwargs):
    error = getattr(reason, "exc", None)
    emit(
        "task.retry",
        component="celery",
        outcome="retry",
        level="WARNING",
        duration_ms=duration(sender),
        recovery="retry",
        retry_status="published"
        if getattr(sender.request, "_clarus_retry_publication", None) == "published"
        else "requested",
        task_state="RETRY",
        **getattr(sender.request, "_clarus_retry_context", {}),
        **(exception_fields(error) if error is not None else {}),
    )


@safe_signal
def succeeded(sender=None, **kwargs):
    emit(
        "task.succeeded",
        component="celery",
        outcome="success",
        duration_ms=duration(sender),
    )


@safe_signal
def failed(sender=None, task_id=None, exception=None, **kwargs):
    # Parent-side worker loss cannot recover child-local ContextVars.
    fields = exception_fields(exception) if exception is not None else {}
    worker_lost = type(exception).__name__ == "WorkerLostError"
    token = None
    if context().get("task_id") != task_id:
        token = replace_context(service="worker")
    try:
        emit(
            "task.failed",
            service="worker",
            component="celery",
            outcome="failure",
            level="ERROR",
            task_id=task_id,
            task_name=getattr(sender, "name", None),
            duration_ms=duration(sender),
            error_code="worker_lost" if worker_lost else "task_failed",
            **fields,
        )
    finally:
        if token is not None:
            reset_context(token)


@safe_signal
def finished(sender=None, state=None, retval=None, **kwargs):
    from celery.exceptions import Reject
    from kombu.exceptions import OperationalError

    request = sender.request
    trusted = getattr(request, "_clarus_retry_context", None)
    try:
        # Task.retry converts a failed S.apply_async into Reject(requeue=False).
        # Observe the actual postrun state; never alter that delivery decision.
        if (
            state == "REJECTED"
            and isinstance(retval, Reject)
            and retval.requeue is False
            and isinstance(retval.reason, OperationalError)
            and trusted is not None
            and getattr(request, "_clarus_retry_publication", None) != "published"
        ):
            emit(
                "task.publish_failed",
                component="celery",
                outcome="rejected",
                level="ERROR",
                task_id=request.id,
                task_name=sender.name,
                attempt=request.retries + 1,
                task_state="REJECTED",
                retry_status="publish_failed",
                error_code="publish_failed",
                error_category="connection",
                recovery="reindex"
                if sender.name == "apps.documents.tasks.index_document"
                else "reprocess",
                **trusted,
                **exception_fields(retval.reason),
            )
    finally:
        token = getattr(request, "_clarus_token", None)
        if token is not None:
            reset_context(token)
            del request._clarus_token
        for field in ("_clarus_retry_context", "_clarus_retry_publication"):
            if hasattr(request, field):
                delattr(request, field)


@safe_signal
def rejected(sender=None, message=None, **kwargs):
    headers = getattr(message, "headers", None) or {}
    emit(
        "task.rejected",
        service="worker",
        component="celery",
        outcome="rejected",
        level="WARNING",
        task_id=headers.get("id") or kwargs.get("task_id"),
        task_name=headers.get("task") or getattr(sender, "name", None),
        correlation_id=headers.get("clarus_correlation_id"),
    )


@safe_signal
def revoked(sender=None, request=None, **kwargs):
    headers = (
        getattr(request, "headers", None)
        or getattr(request, "request_dict", None)
        or {}
    )
    token = replace_context(
        service="worker",
        correlation_id=headers.get("clarus_correlation_id"),
        request_id=headers.get("clarus_request_id"),
    )
    try:
        emit(
            "task.revoked",
            component="celery",
            outcome="revoked",
            task_id=getattr(request, "id", None),
            task_name=getattr(request, "name", None),
            attempt=getattr(request, "retries", headers.get("retries", 0)) + 1,
        )
    finally:
        reset_context(token)


@safe_signal
def configure_task_logger(logger=None, **kwargs):
    if logger is not None:
        logger.handlers.clear()
        logger.propagate = True


def register():
    for signal, receiver in (
        (signals.after_setup_task_logger, configure_task_logger),
        (signals.before_task_publish, before_publish),
        (signals.after_task_publish, after_publish),
        (signals.task_prerun, started),
        (signals.task_retry, retried),
        (signals.task_success, succeeded),
        (signals.task_failure, failed),
        (signals.task_postrun, finished),
        (signals.task_rejected, rejected),
        (signals.task_revoked, revoked),
        (signals.task_unknown, rejected),
        (signals.task_internal_error, rejected),
    ):
        signal.connect(
            receiver,
            weak=False,
            dispatch_uid="clarus.observability." + receiver.__name__,
        )
