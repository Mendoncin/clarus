from django.apps import AppConfig
from django.core.signals import got_request_exception


class ObservabilityConfig(AppConfig):
    name = "config.observability"

    def ready(self):
        from .celery_signals import register
        from .middleware import capture_exception

        register()
        got_request_exception.connect(
            capture_exception,
            weak=False,
            dispatch_uid="clarus.observability.http_exception",
        )
