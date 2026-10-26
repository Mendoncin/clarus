import logging

from django.db import transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver

from .models import DocumentFile

logger = logging.getLogger(__name__)


def delete_blob(storage, name):
    try:
        storage.delete(name)
    except Exception:
        # Storage plugins may use backend-specific exceptions. Do not leak keys.
        logger.error("Document file blob cleanup failed; an orphan may remain.")


@receiver(post_delete, sender=DocumentFile)
def schedule_blob_cleanup(sender, instance, using, **kwargs):
    storage, name = instance.file.storage, instance.file.name
    if name:
        transaction.on_commit(
            lambda: delete_blob(storage, name), using=using, robust=True
        )
