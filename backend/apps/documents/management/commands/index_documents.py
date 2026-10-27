from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db.models import Exists, OuterRef

from apps.documents import indexing
from apps.documents.embeddings import EmbeddingError
from apps.documents.models import Chunk, Document


class Command(BaseCommand):
    help = "Synchronously index READY Documents missing current-model chunks."

    def add_arguments(self, parser):
        selector = parser.add_mutually_exclusive_group()
        selector.add_argument("--document-id", type=int)
        selector.add_argument("--all", action="store_true", dest="all_documents")

    def handle(self, *args, **options):
        documents = Document.objects.filter(status=Document.Status.READY)
        if options["document_id"] is not None:
            documents = documents.filter(pk=options["document_id"])
        elif not options["all_documents"]:
            documents = documents.filter(
                ~Exists(
                    Chunk.objects.filter(
                        document_id=OuterRef("pk"),
                        embedding_model=settings.CLARUS_EMBEDDING_MODEL,
                    )
                )
            )
        failures = 0
        for document_id, attempt in (
            documents.order_by("pk")
            .values_list("pk", "processing_attempt")
            .iterator(chunk_size=100)
        ):
            try:
                indexing.index_document(document_id, attempt)
            except EmbeddingError:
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
