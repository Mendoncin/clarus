"""One MVCC statement; only counts, booleans and authorized codes leave SQL."""

from datetime import timedelta

from django.contrib.postgres.expressions import ArraySubquery
from django.db.models import Count, Exists, F, OuterRef, Q, Subquery

from apps.conversations.classification import insufficient_context_predicate
from apps.conversations.knowledge_gap_domains import CATEGORIES, TAXONOMY_VERSION
from apps.conversations.models import Conversation, KnowledgeGapMark, Message

from .monthly import bounds


def cohort_inputs(*, institution_id, month, observation_days, domains=()):
    if type(observation_days) is not int or observation_days <= 0:
        raise ValueError("Explicit observation window required")
    start, end = bounds(month)
    history = Message.objects.filter(conversation_id=OuterRef("pk"))
    first = history.filter(role=Message.Role.USER).order_by("created_at", "pk")
    window = history.filter(
        created_at__gte=OuterRef("first_user"), created_at__lt=OuterRef("window_end")
    )
    users = (
        window.filter(role=Message.Role.USER)
        .order_by()
        .values("conversation_id")
        .annotate(n=Count("pk"))
        .values("n")
    )
    allowed = Q(pk__in=[])
    for domain in domains:
        allowed |= Q(
            conversation__assistant_id=domain.assistant_id,
            category__in=domain.categories,
        )
    marks = (
        KnowledgeGapMark.objects.filter(
            institution_id=institution_id,
            conversation_id=OuterRef("pk"),
            cohort_month=month,
            observation_days=observation_days,
            taxonomy_version=TAXONOMY_VERSION,
            category__in=CATEGORIES,
        )
        .filter(allowed)
        .order_by("category")
        .values("category")
        .distinct()
    )
    rows = (
        Conversation.objects.filter(
            institution_id=institution_id, assistant__institution_id=institution_id
        )
        .annotate(
            first_user=Subquery(first.values("created_at")[:1]),
        )
        .filter(first_user__gte=start, first_user__lt=end)
        .annotate(
            window_end=F("first_user") + timedelta(days=observation_days),
        )
        .annotate(
            questions=Subquery(users),
            answered=Exists(window.filter(role=Message.Role.ASSISTANT)),
            fallback=Exists(window.filter(insufficient_context_predicate())),
            categories=ArraySubquery(marks),
        )
        .values_list("questions", "answered", "fallback", "categories")
    )
    h, f, t = [0, 0, 0], [0, 0], dict.fromkeys(CATEGORIES, 0)
    for questions, answered, fallback, categories in rows.iterator():
        h[0 if questions == 1 else 1 if questions < 5 else 2] += 1
        if answered:
            f[0 if fallback else 1] += 1
        # lcm(1,2,3,4,5)=60. Unknown is never in the fixed domain.
        if categories:
            weight = 60 // len(categories)
            for code in categories:
                t[code] += weight
    return {"H": h, "F": f, "T": list(t.values())}
