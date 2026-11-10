"""Expand atomically; DB defaults also protect writes from old application code."""

import uuid

from django.contrib.postgres.functions import RandomUUID
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("conversations", "0014_immutable_mark_category")]

    operations = [
        migrations.AddField(
            model_name=name,
            name="public_id",
            field=models.UUIDField(null=True, unique=True, editable=False),
        )
        for name in ("conversation", "message")
    ] + [
        migrations.AlterField(
            model_name=name,
            name="public_id",
            field=models.UUIDField(
                null=True,
                unique=True,
                editable=False,
                default=uuid.uuid4,
                db_default=RandomUUID(),
            ),
        )
        for name in ("conversation", "message")
    ]
