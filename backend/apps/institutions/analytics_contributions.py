"""Conversation/month clipping from ONE PostgreSQL statement/MVCC snapshot.

Only roles, deterministic fallback booleans, first-USER time and fixed category
codes cross the SQL boundary. No Message content, owner IDs or question text.
"""

from django.contrib.postgres.expressions import ArraySubquery
from django.db.models import BooleanField, Case, OuterRef, Subquery, Value, When
from django.db.models.functions import JSONObject

from apps.conversations.classification import insufficient_context_predicate
from apps.conversations.knowledge_gap_domains import CATEGORIES, TAXONOMY_VERSION
from apps.conversations.models import Conversation, KnowledgeGapMark, Message


def bounded_inputs(
    *, institution_id, month, profile, domains=(), include_activity=True
):
    from django.db.models import CharField, DateTimeField, JSONField, Q

    from .monthly import bounds

    start, end = bounds(month)
    history = Message.objects.filter(conversation_id=OuterRef("pk"))
    selected = (
        history.filter(created_at__gte=start, created_at__lt=end)
        .order_by("created_at", "pk")
        .annotate(
            item=JSONObject(
                role="role",
                fallback=Case(
                    When(insufficient_context_predicate(), then=Value(True)),
                    default=Value(False),
                    output_field=BooleanField(),
                ),
            )
        )
        .values("item")[: profile.c_messages]
    )
    topic = Value(None, output_field=CharField())
    if domains:
        domain_scope = Q(pk__in=[])
        for domain in domains:
            domain_scope |= Q(
                conversation__assistant_id=domain.assistant_id,
                category__in=domain.categories,
            )
        marks = KnowledgeGapMark.objects.filter(
            institution_id=institution_id,
            conversation_id=OuterRef("pk"),
            month=month,
            taxonomy_version=TAXONOMY_VERSION,
            category__in=CATEGORIES,
        ).filter(domain_scope)
        # Stable lexicographic code order, not queryset iteration/insertion order.
        topic = Subquery(marks.order_by("category", "pk").values("category")[:1])
    first_user = Value(None, output_field=DateTimeField())
    bounded_messages = Value([], output_field=JSONField())
    if include_activity:
        first_user = Subquery(
            history.filter(role=Message.Role.USER)
            .order_by("created_at", "pk")
            .values("created_at")[:1]
        )
        bounded_messages = ArraySubquery(selected)
    rows = (
        Conversation.objects.filter(
            institution_id=institution_id,
            assistant__institution_id=institution_id,
        )
        .annotate(
            first_user=first_user,
            bounded_messages=bounded_messages,
            bounded_topic=topic,
        )
        .values_list("first_user", "bounded_messages", "bounded_topic")
    )
    counts = {
        "conversations": 0,
        "total": 0,
        "assistant": 0,
        "fallback": 0,
        "topics": dict.fromkeys(CATEGORIES, 0),
    }
    # A server cursor still executes one statement: newly committed Messages or
    # marks cannot appear between batches or between related metric inputs.
    for first_user, messages, category in rows.iterator():
        counts["conversations"] += int(
            first_user is not None and start <= first_user < end
        )
        counts["total"] += len(messages)
        answers = [row for row in messages if row["role"] == Message.Role.ASSISTANT][
            : profile.c_assistant
        ]
        counts["assistant"] += len(answers)
        counts["fallback"] += sum(row["fallback"] for row in answers)
        if category is not None:
            counts["topics"][category] += 1
    return counts
