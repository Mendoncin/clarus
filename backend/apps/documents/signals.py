import logging

from config.observability.events import emit, exception_fields
from django.db import transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver

from .models import DocumentFile
from .source_storage import is_remote, record_deletion

logger = logging.getLogger(__name__)


def delete_blob(storage, name, *, document_id, document_file_id=None):
    try:
        storage.delete(name)
    except Exception as error:
        emit(
            "storage.failure",
            component="documents",
            outcome="failure",
            level="ERROR",
            logger=logger,
            legacy_message="Document file blob cleanup failed",
            legacy_extra={
                "document_id": document_id,
                "document_file_id": document_file_id,
                "storage_key": name,
            },
            legacy_exc_info=True,
            document_id=document_id,
            document_file_id=document_file_id,
            error_code="storage_unavailable",
            **exception_fields(error),
        )


@receiver(post_delete, sender=DocumentFile)
def schedule_blob_cleanup(sender, instance, using, **kwargs):
    if is_remote(instance):
        record_deletion(instance, using)
        return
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
