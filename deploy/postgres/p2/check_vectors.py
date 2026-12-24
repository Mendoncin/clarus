"""Exercise the migrated vector column through the P2 runtime connection."""

import math
import os
from uuid import uuid4

import django

django.setup()

from apps.assistants.models import Assistant  # noqa: E402
from apps.documents.embeddings import embed_texts  # noqa: E402
from apps.documents.indexing import search_chunks  # noqa: E402
from apps.documents.models import Chunk, Document  # noqa: E402
from apps.institutions.models import Institution  # noqa: E402
from django.conf import settings  # noqa: E402
from django.db import DatabaseError, connection, transaction  # noqa: E402
from pgvector.django import CosineDistance  # noqa: E402


def expect_error(cursor, sql, parameters, state):
    try:
        with transaction.atomic():
            cursor.execute(sql, parameters)
    except DatabaseError as error:
        cause = error.__cause__
        assert cause.sqlstate == state, cause
        print(f"{state} {cause.diag.message_primary}")
    else:
        raise AssertionError(f"Expected SQLSTATE {state}")


def plan_nodes(plan):
    yield plan["Node Type"], plan.get("Relation Name"), plan.get("Index Name")
    for child in plan.get("Plans", []):
        yield from plan_nodes(child)


def main():
    assert settings.SETTINGS_MODULE == "local_settings"
    assert settings.DATABASES["default"]["HOST"] == "postgres"
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT session_user, current_user, current_setting('cluster_name')"
        )
        assert cursor.fetchone() == (
            "clarus_app",
            "clarus_app",
            os.environ["BK024_P2_TEST_CLUSTER"],
        )
        cursor.execute("""
            SELECT format_type(atttypid, atttypmod) FROM pg_attribute
            WHERE attrelid = 'public.documents_chunk'::regclass
              AND attname = 'embedding'
        """)
        assert cursor.fetchone() == ("vector(1536)",)
        cursor.execute("""
            SELECT count(*) FROM pg_class c JOIN pg_am a ON a.oid = c.relam
            WHERE a.amname IN ('hnsw', 'ivfflat')
        """)
        assert cursor.fetchone() == (0,)

    with transaction.atomic(), connection.cursor() as cursor:
        institution = Institution.objects.create(
            name="P2 vector check", slug=f"bk024-p2-vectors-{uuid4().hex}"
        )
        assistant = Assistant.objects.create(institution=institution, name="P2 check")
        document = Document.objects.create(
            institution=institution,
            assistant=assistant,
            name="Synthetic vectors",
            status=Document.Status.READY,
            processed_text="Synthetic vectors",
        )
        query = "P2 synthetic cosine query"
        basis = embed_texts([query])[0]
        first = basis.index(1.0)
        second = (first + 1) % 1536
        coefficients = [(1, 0), (1, 1), (0, 1), (-1, 0)]
        vectors = []
        # Insert backwards so physical order and primary key differ from distance.
        for position, (x, y) in reversed(list(enumerate(coefficients))):
            embedding = [0.0] * 1536
            embedding[first], embedding[second] = x, y
            vectors.insert(0, embedding)
            Chunk.objects.create(
                document=document,
                institution=institution,
                position=position,
                text=f"Synthetic vector {position}",
                embedding=embedding,
                embedding_model=settings.CLARUS_EMBEDDING_MODEL,
            )

        rows = list(
            Chunk.objects.filter(document=document)
            .annotate(distance=CosineDistance("embedding", basis))
            .order_by("distance", "pk")
        )
        expected = [0.0, 1.0 - math.sqrt(0.5), 1.0, 2.0]
        assert [row.position for row in rows] == list(range(4))
        assert [list(row.embedding) for row in rows] == vectors
        assert all(
            math.isclose(row.distance, distance, abs_tol=1e-7)
            for row, distance in zip(rows, expected, strict=True)
        )

        cursor.execute(
            """
            SELECT position, vector_dims(embedding), embedding <=> %s::vector
            FROM documents_chunk WHERE document_id = %s ORDER BY 3, id
        """,
            (str(basis), document.pk),
        )
        distances = cursor.fetchall()
        assert distances == [(row.position, 1536, row.distance) for row in rows]
        print(
            f"SQL and Django CosineDistance (position, dimensions, distance): {distances}"
        )

        captured = []

        def capture_cosine_sql(execute, sql, params, many, context):
            if "<=>" in sql:
                captured.append((sql, params))
            return execute(sql, params, many, context)

        with connection.execute_wrapper(capture_cosine_sql):
            matches = search_chunks(
                institution_id=institution.pk,
                assistant_id=assistant.pk,
                query=query,
                limit=3,
            )
        assert [row.pk for row in matches] == [row.pk for row in rows[:3]]
        assert [row.score for row in matches] == [1 - row.distance for row in rows[:3]]
        ((sql, parameters),) = captured
        cursor.execute("EXPLAIN (FORMAT JSON, COSTS OFF) " + sql, parameters)
        print(
            f"Retrieval plan (node, relation, index): {list(plan_nodes(cursor.fetchone()[0][0]['Plan']))}"
        )

        insert = """
            INSERT INTO documents_chunk
                (document_id, institution_id, position, text, embedding, embedding_model, created_at)
            VALUES (%s, %s, 4, 'Invalid embedding probe', %s::vector, %s, now())
        """
        for value, state in [
            ("[1,2]", "22000"),
            ("broken", "22P02"),
            ("[NaN]", "22000"),
            ("[Infinity]", "22000"),
            ("[]", "22000"),
            (None, "23502"),
        ]:
            expect_error(
                cursor,
                insert,
                (document.pk, institution.pk, value, settings.CLARUS_EMBEDDING_MODEL),
                state,
            )
        expect_error(
            cursor, "SELECT %s::vector <=> '[1,2]'::vector", (str(basis),), "22000"
        )
        cursor.execute("SELECT '[0,0]'::vector <=> '[1,0]'::vector")
        assert math.isnan(cursor.fetchone()[0])
        print("Cosine distance from a zero vector: NaN")
        cursor.execute("SELECT avg(embedding) FROM documents_chunk WHERE false")
        assert cursor.fetchone() == (None,)
        print("avg(vector) over an empty result: NULL")
        assert Chunk.objects.filter(document=document).count() == 4
        transaction.set_rollback(True)


if __name__ == "__main__":
    main()
