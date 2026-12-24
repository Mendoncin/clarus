from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("documents", "0007_document_recovery")]

    operations = [
        migrations.AddField(
            model_name="document",
            name="processing_task_id",
            field=models.TextField(editable=False, null=True),
        ),
        migrations.AddField(
            model_name="document",
            name="recovery_exhausted_at",
            field=models.DateTimeField(editable=False, null=True),
        ),
    ]
