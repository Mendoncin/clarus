import os

from celery import Celery, Task

from config.process_role import require_runtime

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.production")


class ClarusTask(Task):
    def apply_async(self, *args, **kwargs):
        require_runtime()
        return super().apply_async(*args, **kwargs)


class ClarusCelery(Celery):
    @property
    def Worker(self):
        require_runtime()
        return super().Worker

    @property
    def WorkController(self):
        require_runtime()
        return super().WorkController

    @property
    def Beat(self):
        require_runtime()
        return super().Beat

    def send_task(self, *args, **kwargs):
        require_runtime()
        return super().send_task(*args, **kwargs)


app = ClarusCelery("config", task_cls=ClarusTask)
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
