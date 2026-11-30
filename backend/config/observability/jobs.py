"""Publication boundary for transaction callbacks; does not change retry policy."""

from .events import emit, exception_fields, scoped_context


def publish(task, *args, logger=None, legacy_message=None, legacy_extra=None, **fields):
    with scoped_context(**fields):
        try:
            return task.delay(*args)
        except Exception as error:
            emit(
                "task.publish_failed",
                component="celery",
                outcome="failure",
                level="ERROR",
                task_name=task.name,
                task_id=None,
                attempt=1,
                error_code="publish_failed",
                logger=logger,
                legacy_message=legacy_message,
                legacy_extra=legacy_extra,
                **fields,
                **exception_fields(error),
            )
            # This new publication has no confirmed child task ID. Never borrow
            # the executing parent's ID from ContextVars. robust=True already
            # suppressed this same failure after logging it twice historically.
            return None
