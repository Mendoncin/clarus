"""Opt-in retry options; each task must name its transient exceptions."""

RETRY_POLICY = {
    "retry_backoff": True,
    "retry_backoff_max": 300,
    "retry_jitter": True,
    "max_retries": 3,
}
