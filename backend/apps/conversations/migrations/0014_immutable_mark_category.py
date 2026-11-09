"""RR-5: prevent reassignment of already captured semantic evidence.

Additive guard only; 0010–0013, historical rows, deadlines and releases are intact.
Preparation timestamps still rely on the authorized server command/DB role.
"""

from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("conversations", "0013_thematic_integrity_guards"),
    ]

    operations = [
        migrations.RunSQL(
            """
            CREATE FUNCTION kg_mark_category_immutable() RETURNS trigger AS $$
            BEGIN
              IF NEW.category IS DISTINCT FROM OLD.category THEN
                RAISE EXCEPTION 'Captured mark category is immutable'
                  USING ERRCODE='23514';
              END IF;
              RETURN NEW;
            END;
            $$ LANGUAGE plpgsql;
            CREATE TRIGGER kg_mark_category_immutable
              BEFORE UPDATE OF category ON conversations_knowledgegapmark
              FOR EACH ROW EXECUTE FUNCTION kg_mark_category_immutable();
            """,
            """
            DROP TRIGGER kg_mark_category_immutable ON conversations_knowledgegapmark;
            DROP FUNCTION kg_mark_category_immutable();
            """,
        ),
    ]
