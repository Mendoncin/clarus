from django.db import migrations
from pgvector.django import VectorExtension


class Migration(migrations.Migration):
    dependencies = [("documents", "0004_document_processing_attempt_and_more")]

    operations = [VectorExtension()]
