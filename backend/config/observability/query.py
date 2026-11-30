"""Read-only causal reconstruction. No identifiers must be supplied except HTTP ID."""

from .events import valid_id


def reconstruct(events, request_id):
    if not valid_id(request_id):
        raise ValueError("invalid_request_id")
    correlations, tasks = {request_id}, set()
    selected = set()
    changed = True
    while changed:
        changed = False
        for index, event in enumerate(events):
            if index in selected:
                continue
            if (
                event.get("request_id") == request_id
                or event.get("correlation_id") in correlations
                or event.get("task_id") in tasks
            ):
                selected.add(index)
                if valid_id(event.get("correlation_id")):
                    correlations.add(event["correlation_id"])
                if valid_id(event.get("task_id")):
                    tasks.add(event["task_id"])
                changed = True
    return [event for index, event in enumerate(events) if index in selected]
