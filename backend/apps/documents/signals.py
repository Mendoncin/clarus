import logging

from django.db import transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver

from .models import DocumentFile

logger = logging.getLogger(__name__)


def delete_blob(storage, name, *, document_id, document_file_id=None):
    try:
        storage.delete(name)
    except Exception:
        # Internal operational context only; never included in API responses.
        logger.exception(
            "Document file blob cleanup failed: document_id=%s "
            "document_file_id=%s storage_key=%s; an orphan may remain.",
            document_id,
            document_file_id,
            name,
            extra={
                "document_id": document_id,
                "document_file_id": document_file_id,
                "storage_key": name,
            },
        )


@receiver(post_delete, sender=DocumentFile)
def schedule_blob_cleanup(sender, instance, using, **kwargs):
    storage, name = instance.file.storage, instance.file.name
    document_id, document_file_id = instance.document_id, instance.pk
    if name:
        transaction.on_commit(
            lambda: delete_blob(
                storage,
                name,
                document_id=document_id,
                document_file_id=document_file_id,
            ),
            using=using,
            robust=True,
        )
