"""Record the v2 deployment boundary, independently of private tenant activity.

Data-only: do not reclassify, relabel, backdate, overwrite or delete old records.
Ordinary re-execution is idempotent. Downgrade invalidates ONLY the v2 coverage
metadata; reapplying starts a fresh deployment epoch, never assumes continuity.
"""

from django.db import migrations
from django.utils import timezone


def seed_v2_epoch(apps, schema_editor):
    apps.get_model("conversations", "KnowledgeGapCaptureEpoch").objects.using(
        schema_editor.connection.alias
    ).get_or_create(taxonomy_version=2, defaults={"started_at": timezone.now()})


def invalidate_v2_epoch(apps, schema_editor):
    # No FK targets this metadata. Marks, snapshots and source records survive;
    # missing coverage is fail-closed until a subsequent forward deployment.
    apps.get_model("conversations", "KnowledgeGapCaptureEpoch").objects.using(
        schema_editor.connection.alias
    ).filter(taxonomy_version=2).delete()


class Migration(migrations.Migration):
    dependencies = [
        (
            "conversations",
            "0005_knowledgegapcaptureepoch_knowledgegapcoveragefailure_and_more",
        ),
    ]
    operations = [migrations.RunPython(seed_v2_epoch, invalidate_v2_epoch)]
