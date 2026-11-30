from config.observability.events import new_id, scoped_context
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db.models import Exists, OuterRef

from apps.documents import indexing
from apps.documents.embeddings import EmbeddingError
from apps.documents.limits import DocumentProcessingError
from apps.documents.models import Chunk, Document


class Command(BaseCommand):
    help = "Synchronously index READY Documents missing current-model chunks."

    def add_arguments(self, parser):
        selector = parser.add_mutually_exclusive_group()
        selector.add_argument("--document-id", type=int)
        selector.add_argument("--all", action="store_true", dest="all_documents")

    def handle(self, *args, **options):
        with scoped_context(
            service="command", correlation_id=new_id(), correlation_origin="command"
        ):
            return self._handle(*args, **options)

    def _handle(self, *args, **options):
        document_id = options["document_id"]
        if document_id is not None and options["all_documents"]:
            raise CommandError("--document-id and --all cannot be used together.")
        if document_id is not None:
            document = (
                Document.objects.filter(pk=document_id)
                .values("status", "processing_attempt")
                .first()
            )
            if document is None:
                self.stdout.write(f"Document {document_id} skipped: not found")
                return
            if document["status"] != Document.Status.READY:
                self.stdout.write(f"Document {document_id} skipped: not READY")
                return
            candidates = [(document_id, document["processing_attempt"])]
        else:
            documents = Document.objects.filter(status=Document.Status.READY)
            if not options["all_documents"]:
                documents = documents.filter(
                    ~Exists(
                        Chunk.objects.filter(
                            document_id=OuterRef("pk"),
                            embedding_model=settings.CLARUS_EMBEDDING_MODEL,
                        )
                    )
                )
            candidates = (
                documents.order_by("pk")
                .values_list("pk", "processing_attempt")
                .iterator(chunk_size=100)
            )
        failures = 0
        for document_id, attempt in candidates:
            try:
                indexing.index_document(document_id, attempt)
            except (EmbeddingError, DocumentProcessingError):
                failures += 1
                # Never print raw provider payloads or configuration values.
                self.stderr.write(
                    f"Indexing failed: document_id={document_id} processing_attempt={attempt}"
                )
            else:
                self.stdout.write(
                    f"Indexing completed (or obsolete): document_id={document_id} processing_attempt={attempt}"
                )
        if failures:
            raise CommandError(f"{failures} Document(s) failed indexing.")
