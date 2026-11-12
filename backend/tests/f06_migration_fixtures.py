"""Snapshots of pre-F06 columns for explicit historical schema dismantling tests.

Only test owners bypass the production UUID downgrade guard. These tests drop and
recreate the UUID columns; real F06 forward/rollback invariants have separate tests.
"""


def pre_uuid_values(queryset):
    return list(
        queryset.values(
            *(
                field.attname
                for field in queryset.model._meta.concrete_fields
                if field.name != "public_id"
            )
        )
    )
