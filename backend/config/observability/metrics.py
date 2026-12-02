"""M-01–M-10 from a finite JSONL input; per-invocation state, never a registry.

Counts describe observed events, not complete traffic or billing. Buckets are
cumulative milliseconds, not SLOs. No institutional or identity labels exist.
"""

import hashlib
import json
from collections import Counter

from .events import ENUMS, ERROR_CODES, INT_FIELDS, STAGES, validate_event
from .query import reconstruct

TASKS = frozenset(
    {
        "config.tasks.ping",
        "apps.documents.tasks.process_document",
        "apps.documents.tasks.index_document",
    }
)
MODELS = frozenset({"gpt-6-luna", "text-embedding-3-small"})
ROUTES = frozenset(
    {
        "auth",
        "documents",
        "conversations",
        "widget",
        "integration",
        "administration",
        "health",
        "other",
    }
)
BUCKETS_MS = (
    1,
    5,
    10,
    25,
    50,
    100,
    250,
    500,
    1000,
    2500,
    5000,
    10000,
    30000,
    60000,
    120000,
)
TOKEN_FIELDS = frozenset(field for field in INT_FIELDS if field.endswith("tokens"))
TASK_EVENTS = frozenset(
    {
        "published",
        "publish_failed",
        "started",
        "retry",
        "succeeded",
        "failed",
        "rejected",
        "revoked",
    }
)
LABELS = {
    "http_requests_total": {
        "method": ENUMS["method"],
        "route": ROUTES,
        "outcome": ENUMS["outcome"],
        "status_class": {"1xx", "2xx", "3xx", "4xx", "5xx"},
    },
    "http_duration": {"route": ROUTES},
    "task_outcomes_total": {"task": TASKS, "outcome": TASK_EVENTS},
    "task_duration": {"task": TASKS},
    "task_queue_delay": {"task": TASKS},
    "provider_calls_total": {
        "operation": ENUMS["operation"],
        "model": MODELS,
        "outcome": {"success", "failure"},
    },
    "provider_duration": {
        "operation": ENUMS["operation"],
        "model": MODELS,
        "outcome": {"success", "failure"},
    },
    "rag_turns_total": {"channel": ENUMS["channel"], "outcome": ENUMS["outcome"]},
    "rag_duration": {"channel": ENUMS["channel"], "outcome": ENUMS["outcome"]},
    "document_outcomes_total": {
        "operation": {"processing", "indexing"},
        "stage": STAGES | {"none"},
        "code": ERROR_CODES | {"none"},
        "outcome": {"success", "failure", "retry", "obsolete"},
    },
    "document_duration": {
        "operation": {"processing", "indexing"},
        "stage": STAGES | {"none"},
        "code": ERROR_CODES | {"none"},
        "outcome": {"success", "failure", "retry", "obsolete"},
    },
    "tokens_reported_total": {
        "operation": ENUMS["operation"],
        "model": MODELS,
        "kind": TOKEN_FIELDS,
    },
    "usage_unknown_calls_total": {
        "operation": ENUMS["operation"],
        "usage_status": {"not_returned", "invalid", "unknown"},
    },
    "throttle_denied_total": {"scope": ENUMS["scope"]},
    "documents_backlog": {
        "state": {
            "pending_no_file",
            "pending_with_file",
            "pending_with_file_no_start_observed",
            "processing",
            "processing_potentially_stuck",
            "ready",
            "ready_without_current_chunks",
            "failed",
        }
    },
}


def validate_labels(name, labels):
    allowed = LABELS.get(name)
    if allowed is None or set(labels) != set(allowed):
        raise ValueError("invalid_metric_labels")
    if any(
        type(value) is not str or value not in allowed[key]
        for key, value in labels.items()
    ):
        raise ValueError("invalid_metric_label_value")
    return tuple(sorted(labels.items()))


def route_group(route):
    route = (route or "").replace("^", "")
    if "widget/" in route:
        return "widget"
    if "integration/" in route:
        return "integration"
    if "documents" in route:
        return "documents"
    if "conversations" in route or "feedback" in route or "chat" in route:
        return "conversations"
    if route.startswith("health/"):
        return "health"
    if any(part in route for part in ("auth/", "login", "logout", "acesso/")):
        return "auth"
    if (
        route.startswith(("admin/", "painel/"))
        or "institutions" in route
        or "assistants" in route
    ):
        return "administration"
    return "other"


def no_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate_json_key")
        result[key] = value
    return result


def read_events(lines):
    coverage = {
        "lines_received": 0,
        "valid_lines": 0,
        "invalid_lines": 0,
        "duplicates_detected": 0,
        "conflicting_duplicates": 0,
        "events_without_stable_id": 0,
        "collection_completeness": "unknown",
        "totals_scope": "observed_only",
    }
    events, seen = [], {}
    for line in lines:
        coverage["lines_received"] += 1
        try:
            if len(line) > 65536:
                raise ValueError("oversized_line")
            event = json.loads(line, object_pairs_hook=no_duplicate_keys)
            if not validate_event(event):
                raise ValueError("invalid_schema")
        except (ValueError, TypeError, OverflowError, AttributeError, RecursionError):
            coverage["invalid_lines"] += 1
            continue
        coverage["valid_lines"] += 1
        if event["event"] == "provider.call":
            identity = ("provider.call", event["call_id"])
        elif "event_id" in event:
            identity = ("event", event["event_id"])
        elif (
            event["event"].startswith("task.")
            and "task_id" in event
            and "attempt" in event
            and not event.get("redelivered")
        ):
            identity = (event["event"], event["task_id"], event["attempt"])
        else:
            identity = None
            coverage["events_without_stable_id"] += 1
        digest = hashlib.sha256(
            json.dumps(event, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        if identity is not None:
            if identity in seen:
                coverage["duplicates_detected"] += 1
                coverage["conflicting_duplicates"] += seen[identity] != digest
                continue
            seen[identity] = digest
        events.append(event)
    return events, coverage


class Batch:
    def __init__(self):
        self.counters = Counter()
        self.histograms = {}

    def counter(self, name, labels, value=1):
        self.counters[(name, validate_labels(name, labels))] += value

    def duration(self, name, labels, value):
        if value is None:
            return
        key = (name, validate_labels(name, labels))
        item = self.histograms.setdefault(
            key,
            {
                "count": 0,
                "sum_ms": 0,
                "min_ms": value,
                "max_ms": value,
                "buckets": [0] * (len(BUCKETS_MS) + 1),
            },
        )
        item["count"] += 1
        item["sum_ms"] += value
        item["min_ms"] = min(item["min_ms"], value)
        item["max_ms"] = max(item["max_ms"], value)
        for index, bound in enumerate(BUCKETS_MS):
            if value <= bound:
                item["buckets"][index] += 1
        item["buckets"][-1] += 1

    def output(self):
        rows = []
        for (name, labels), value in sorted(self.counters.items()):
            rows.append(
                {
                    "name": name,
                    "type": "counter",
                    "labels": dict(labels),
                    "value": value,
                }
            )
        for (name, labels), item in sorted(self.histograms.items()):
            rows.append(
                {
                    "name": name,
                    "type": "histogram",
                    "unit": "ms",
                    "labels": dict(labels),
                    "value": {
                        "count": item["count"],
                        "sum_ms": round(item["sum_ms"], 3),
                        "min_ms": item["min_ms"],
                        "max_ms": item["max_ms"],
                        "buckets": [
                            {"upper_bound_ms": bound, "count": count}
                            for bound, count in zip(
                                (*BUCKETS_MS, "+Inf"), item["buckets"], strict=True
                            )
                        ],
                    },
                }
            )
        return sorted(rows, key=lambda row: (row["name"], tuple(row["labels"].items())))


def aggregate(lines, *, request_id=None):
    events, coverage = read_events(lines)
    coverage["unique_valid_events"] = len(events)
    if request_id is not None:
        events = reconstruct(events, request_id)
    coverage["events_selected"] = len(events)
    coverage["selection"] = "causal_chain" if request_id is not None else "entire_input"
    batch = Batch()
    usage = Counter(
        {state: 0 for state in ("reported", "not_returned", "invalid", "unknown")}
    )
    published, started, terminal, revoked = set(), set(), set(), set()
    coverage.update(
        usable_events=0,
        ignored_events=0,
        rejected_labels=0,
        queue_delays_observed=0,
        telemetry_degraded_events=0,
    )
    for event in events:
        name = event["event"]
        task_key = (event.get("task_id"), event.get("attempt"))
        if name == "task.published" and all(task_key):
            published.add(task_key)
        elif name == "task.started" and all(task_key):
            started.add(task_key)
        elif name in {"task.retry", "task.succeeded", "task.failed"} and all(task_key):
            terminal.add(task_key)
        elif name == "task.revoked" and all(task_key):
            revoked.add(task_key)
        elif (
            name == "task.publish_failed"
            and event.get("task_state") == "REJECTED"
            and all(task_key)
        ):
            terminal.add(task_key)
        try:
            if name == "http.request":
                route = route_group(event.get("route"))
                batch.counter(
                    "http_requests_total",
                    {
                        "method": event.get("method"),
                        "route": route,
                        "outcome": event["outcome"],
                        "status_class": str(event.get("status_code", 0) // 100) + "xx",
                    },
                )
                batch.duration(
                    "http_duration", {"route": route}, event.get("duration_ms")
                )
            elif name.startswith("task."):
                labels = {"task": event.get("task_name")}
                batch.counter(
                    "task_outcomes_total", {**labels, "outcome": name.split(".", 1)[1]}
                )
                if name in {"task.retry", "task.succeeded", "task.failed"}:
                    batch.duration("task_duration", labels, event.get("duration_ms"))
                if name == "task.started" and "queue_delay_ms" in event:
                    batch.duration("task_queue_delay", labels, event["queue_delay_ms"])
                    coverage["queue_delays_observed"] += 1
            elif name == "provider.call":
                labels = {
                    "operation": event["operation"],
                    "model": event["model"],
                    "outcome": event["outcome"],
                }
                # Validate every label before recording this call or its usage.
                validate_labels("provider_calls_total", labels)
                batch.counter("provider_calls_total", labels)
                batch.duration("provider_duration", labels, event["duration_ms"])
                usage[event["usage_status"]] += 1
                if event["usage_status"] == "reported":
                    for field in sorted(TOKEN_FIELDS & event.keys()):
                        batch.counter(
                            "tokens_reported_total",
                            {
                                "operation": event["operation"],
                                "model": event["model"],
                                "kind": field,
                            },
                            event[field],
                        )
                else:
                    batch.counter(
                        "usage_unknown_calls_total",
                        {
                            "operation": event["operation"],
                            "usage_status": event["usage_status"],
                        },
                    )
            elif name == "rag.turn":
                labels = {"channel": event.get("channel"), "outcome": event["outcome"]}
                batch.counter("rag_turns_total", labels)
                batch.duration("rag_duration", labels, event.get("duration_ms"))
            elif name in {"document.processing", "document.indexing"}:
                labels = {
                    "operation": name.split(".")[1],
                    "stage": event.get("failed_stage", "none"),
                    "code": event.get("error_code", "none"),
                    "outcome": event["outcome"],
                }
                batch.counter("document_outcomes_total", labels)
                batch.duration("document_duration", labels, event.get("duration_ms"))
            elif name == "throttle.denied":
                batch.counter(
                    "throttle_denied_total", {"scope": event.get("scope", "unknown")}
                )
            else:
                coverage["ignored_events"] += 1
                coverage["telemetry_degraded_events"] += name == "telemetry.degraded"
                continue
            coverage["usable_events"] += 1
        except ValueError:
            coverage["rejected_labels"] += 1
    observed_calls = sum(usage.values())
    coverage["usage"] = {
        "calls_observed": observed_calls,
        "by_status": dict(sorted(usage.items())),
        "reported_fraction": round(usage["reported"] / observed_calls, 6)
        if observed_calls
        else None,
    }
    coverage["inferable_gaps"] = {
        "published_without_start": len(published - started - revoked),
        "started_without_terminal": len(started - terminal - revoked),
        "terminal_without_start": len(terminal - started),
    }
    return {
        "schema": "clarus.operational-metrics/1",
        "metrics": batch.output(),
        "coverage": coverage,
    }
