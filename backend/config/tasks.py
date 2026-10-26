from celery import shared_task


@shared_task
def ping():
    """Prove worker execution without accessing domain state."""
    return "pong"
