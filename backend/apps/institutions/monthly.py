"""Tenant-scoped monthly calculations and immutable, disclosure-only snapshots."""

from copy import deepcopy
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from django.conf import settings
from django.db import DatabaseError, transaction
from django.utils import timezone
from rest_framework.exceptions import APIException, NotFound, ValidationError

from apps.conversations.knowledge_gap_coverage import (
    coverage_lock,
    current_interval,
    month_covered,
    observe_operational_time,
    public_deadline,
)
from apps.conversations.knowledge_gap_domains import (
    institution_policies,
    publishable_policies,
)
from apps.conversations.knowledge_gap_retention import mark_deadline, retention_days
from apps.conversations.knowledge_gaps import CATEGORIES, TAXONOMY_VERSION
from apps.conversations.models import (
    KnowledgeGapCaptureEpoch,
    KnowledgeGapCaptureInterval,
    KnowledgeGapCoverageFailure,
    KnowledgeGapMark,
)

from . import disclosure as policy
from .analytics_contributions import bounded_inputs
from .models import AnalyticsMonthlyPublication, AnalyticsPrivacyRelease, Institution
from .privacy import privacy_profile
from .privacy_accounting import reserve_release


class PublicationUnavailable(APIException):
    status_code = 503
    default_detail = "Não foi possível consolidar o Analytics. Tente novamente."


def next_month(month):
    return date(month.year + (month.month == 12), month.month % 12 + 1, 1)


def previous_month(month):
    return (month - timedelta(days=1)).replace(day=1)


def bounds(month):
    return (
        datetime.combine(month, datetime.min.time(), tzinfo=UTC),
        datetime.combine(next_month(month), datetime.min.time(), tzinfo=UTC),
    )


def eligible(month, *, now):
    return now.astimezone(UTC) >= bounds(month)[1] + timedelta(days=7)


def first_month():
    return date.fromisoformat(settings.CLARUS_ANALYTICS_FIRST_MONTH + "-01")


def available_months(*, now):
    months, month = [], first_month()
    while eligible(month, now=now):
        months.append(month.strftime("%Y-%m"))
        month = next_month(month)
    return list(reversed(months))


def analytics_month(month, *, now):
    current = now.astimezone(UTC).date().replace(day=1)
    if month is None:
        months = available_months(now=now)
        return (
            date.fromisoformat(months[0] + "-01") if months else previous_month(current)
        )
    if month >= current:
        raise ValidationError(
            {"month": "Use somente meses completos no calendário UTC."}
        )
    if month < first_month():
        raise NotFound("Mês anterior ao início do suporte de Analytics.")
    return month


def activity_counts(*, institution_id, month):
    """Bounded private intermediate values, never persisted or serialized."""
    counts = bounded_inputs(
        institution_id=institution_id, month=month, profile=privacy_profile()
    )
    return {key: value for key, value in counts.items() if key != "topics"}


def knowledge_state(code):
    return {
        "state": code,
        "taxonomy_version": TAXONOMY_VERSION,
        "coverage": "partial",
        "themes": [],
    }


def withheld_payload(code="withheld_by_policy"):
    return {
        "utilization": {
            "conversations_started": policy.state(code),
            "messages": policy.state(code),
        },
        "fallback": policy.state(code),
        "knowledge": knowledge_state(code),
    }


@transaction.atomic
def knowledge_context(*, institution_id, month, now=None):
    if not policy.authorized("themes"):
        return (), "withheld_by_policy"
    Institution.objects.select_for_update().only("pk").get(pk=institution_id)
    # An explicit request/command timestamp may predate waiting for the parent
    # lock. It must never extend eligibility past the actual expiry instant.
    checked_at = timezone.now()
    if now is not None:
        checked_at = max(checked_at, now)
    coverage_lock()
    checked_at = observe_operational_time(checked_at)
    if not month_covered(month=month, now=checked_at):
        return (), "not_classified"
    deadline = public_deadline(
        institution_id=institution_id, month=month, now=checked_at
    )
    if deadline is None or checked_at >= deadline:
        # Expired source data is unavailable even before the scheduled physical
        # purge. Never consolidate a late snapshot from overdue derived records.
        return (), "not_classified"
    start, _ = bounds(month)
    domains = publishable_policies(institution_id, start=start)
    if not domains:
        return (), "withheld_by_policy" if institution_policies(
            institution_id
        ) else "not_classified"
    epoch = KnowledgeGapCaptureEpoch.objects.filter(
        taxonomy_version=TAXONOMY_VERSION
    ).first()
    if not epoch or epoch.started_at > start:
        return (), "not_classified"
    return domains, None


@transaction.atomic
def protected_knowledge(
    *, institution_id, month, now=None, inputs=None, context=None, profile=None
):
    if not policy.authorized("themes"):
        return knowledge_state("withheld_by_policy")
    Institution.objects.select_for_update().only("pk").get(pk=institution_id)
    domains, unavailable = (
        context
        if context is not None
        else knowledge_context(institution_id=institution_id, month=month, now=now)
    )
    if unavailable:
        return knowledge_state(unavailable)
    profile = profile or privacy_profile()
    if inputs is None:
        inputs = bounded_inputs(
            institution_id=institution_id,
            month=month,
            profile=profile,
            domains=domains,
            include_activity=False,
        )
    # Iterate the ENTIRE fixed domain, including zero raw counts. Selecting a
    # category/recurrence state is exclusively post-processing protected counts.
    allowed_categories = {code for domain in domains for code in domain.categories}
    categories = []
    for code in CATEGORIES:
        recurring = policy.theme_recurs(inputs["topics"][code], profile=profile)
        # Public domain approval is deterministic post-processing; noise must
        # never authorize a category outside that domain's reviewed allowlist.
        if recurring and code in allowed_categories:
            categories.append(code)
    result = knowledge_state("classified" if categories else "insufficient_data")
    result["themes"] = [
        {"category": code, "state": "recurring"}
        for code in sorted(categories, key=lambda c: CATEGORIES[c])
    ]
    return result


def publish_month(*, institution_id, month, now):
    """No force option. A parent row lock serializes simultaneous first access.

    Existing snapshots are never updated. A new definition/configuration cannot
    redraw a spent month. Calculation errors roll back snapshot AND budget.
    """
    from .analytics import validate_public_payload

    if not (policy.authorized("activity") or policy.authorized("themes")):
        return None
    if month < first_month() or not eligible(month, now=now):
        return None
    with transaction.atomic():
        Institution.objects.select_for_update().get(pk=institution_id)
        mark_deadline(institution_id=institution_id, month=month)
        existing = AnalyticsMonthlyPublication.objects.filter(
            institution_id=institution_id, month=month
        )
        snapshot = existing.filter(
            definitions_version=policy.DEFINITIONS_VERSION
        ).first()
        if snapshot:
            AnalyticsPrivacyRelease.objects.get_or_create(
                institution_id=institution_id,
                month=month,
                defaults={"legacy": True, "charge_ratio": "unknown"},
            )
            return snapshot
        authorizations = (policy.authorized("activity"), policy.authorized("themes"))
        if not any(authorizations):
            return None
        profile = privacy_profile()
        version = policy.publication_policy_version()
        # Legacy rows count as spent too, even if they bypassed normal writers.
        if (
            existing.exists()
            or reserve_release(institution_id=institution_id, month=month) is None
        ):
            return None
        context = knowledge_context(institution_id=institution_id, month=month, now=now)
        counts = None
        if authorizations[0] or context[0]:
            counts = bounded_inputs(
                institution_id=institution_id,
                month=month,
                profile=profile,
                domains=context[0],
                include_activity=authorizations[0],
            )
        payload = withheld_payload()
        if authorizations[0]:
            scope = {"institution_id": institution_id, "month": month}
            payload["utilization"] = {
                "conversations_started": policy.count_band(
                    counts["conversations"],
                    **scope,
                    metric="conversations",
                    profile=profile,
                ),
                "messages": policy.count_band(
                    counts["total"], **scope, metric="messages", profile=profile
                ),
            }
            payload["fallback"] = policy.fallback_interval(
                counts["fallback"],
                counts["assistant"],
                **scope,
                metric="fallback",
                profile=profile,
            )
        payload["knowledge"] = protected_knowledge(
            institution_id=institution_id,
            month=month,
            now=now,
            inputs=counts,
            context=context,
            profile=profile,
        )
        validate_public_payload(payload)
        # Recheck before the only persistence point, shared by API and command.
        if (
            (policy.authorized("activity"), policy.authorized("themes"))
            != authorizations
            or privacy_profile().fingerprint != profile.fingerprint
            or policy.publication_policy_version() != version
        ):
            transaction.set_rollback(True)
            return None
        # Establish the first-publication limit in the SAME transaction as its
        # snapshot, including when themes are withheld. Use the start of this
        # insertion as a conservative bound on auto_now_add's published_at.
        published_at = timezone.now()
        mark_deadline(
            institution_id=institution_id, month=month, published_at=published_at
        )
        deadline = public_deadline(
            institution_id=institution_id,
            month=month,
            now=max(now, published_at),
            published_at=published_at,
        )
        if (
            deadline is None or max(now, timezone.now()) >= deadline
        ) and policy.authorized("themes"):
            payload["knowledge"] = knowledge_state("not_classified")
        return AnalyticsMonthlyPublication.objects.create(
            institution_id=institution_id,
            month=month,
            definitions_version=policy.DEFINITIONS_VERSION,
            policy_version=version,
            payload=payload,
        )


def monthly_report(*, institution_id, month, now):
    from .analytics import feedback_analytics, validate_public_payload

    payload = withheld_payload()
    publication = {"state": "withheld_by_policy"}
    try:
        if policy.authorized("activity") or policy.authorized("themes"):
            if not eligible(month, now=now):
                payload = withheld_payload("not_consolidated")
                publication = {"state": "not_consolidated"}
            else:
                snapshot = publish_month(
                    institution_id=institution_id, month=month, now=now
                )
                if (
                    snapshot
                    and snapshot.definitions_version == policy.DEFINITIONS_VERSION
                    and snapshot.policy_version
                    in {policy.policy_version(), policy.publication_policy_version()}
                ):
                    payload = deepcopy(snapshot.payload)
                    # Sanitize at the read boundary BEFORE validation. Old theme
                    # payloads must neither leak nor break authorized Feedback /
                    # utilization when the classifier/schema has changed.
                    knowledge = payload.get("knowledge", {})
                    if (
                        snapshot.policy_version != policy.publication_policy_version()
                        or not policy.authorized("themes")
                        or not isinstance(knowledge, dict)
                        or knowledge.get("taxonomy_version") != TAXONOMY_VERSION
                        or not publishable_policies(
                            institution_id, start=bounds(month)[0]
                        )
                    ):
                        payload["knowledge"] = knowledge_state("withheld_by_policy")
                    validate_public_payload(payload)
                    publication = {
                        "state": "published",
                        "published_at": snapshot.published_at,
                    }
        if not policy.authorized("activity"):
            payload["utilization"] = withheld_payload()["utilization"]
            payload["fallback"] = policy.state("withheld_by_policy")
        if not policy.authorized("themes"):
            payload["knowledge"] = knowledge_state("withheld_by_policy")
        validate_public_payload(payload)
        start, end = bounds(month)
        feedback = feedback_analytics(
            institution_id=institution_id, start=start, end_exclusive=end
        )["feedback"]
    except (DatabaseError, ValueError, KeyError, TypeError):
        raise PublicationUnavailable() from None
    return {
        "definitions_version": policy.DEFINITIONS_VERSION,
        "policy_version": policy.publication_policy_version(),
        "month": month.strftime("%Y-%m"),
        "available_months": available_months(now=now),
        "publication": publication,
        "utilization": payload["utilization"],
        "quality": {
            "feedback": feedback,
            "feedback_semantics": "current_state_by_created_at",
            "fallback": payload["fallback"],
        },
        "knowledge": payload["knowledge"],
    }


@dataclass
class CleanupStats:
    """Only successfully committed scopes contribute, including on partial failure."""

    deleted_marks: int = 0
    processed_scopes: int = 0
    affected_scopes: int = 0


def cleanup_marks(*, now, stats=None):
    """Purge expired derived marks whether or not a publication exists.

    Deletion and durable coverage invalidation commit together under the SAME
    parent lock as capture/publication. Never remove Conversation/Message/Feedback.
    """
    retention_days()  # Validate configuration even when there are no records.
    with transaction.atomic():
        coverage_lock()
        if (
            KnowledgeGapCaptureInterval.objects.exists()
            and current_interval(now=timezone.now()) is None
        ):
            raise ValueError(
                "Capture runtime does not match recorded operational configuration"
            )
        now = observe_operational_time(now)
    if stats is None:
        stats = CleanupStats()
    scopes = (
        KnowledgeGapMark.objects.order_by()
        .values_list("institution_id", "month")
        .distinct()
    )
    deleted = 0
    for institution_id, month in scopes.iterator():
        with transaction.atomic():
            Institution.objects.select_for_update().get(pk=institution_id)
            count = 0
            if now >= mark_deadline(
                institution_id=institution_id, month=month, now=now
            ):
                marks = KnowledgeGapMark.objects.filter(
                    institution_id=institution_id, month=month
                )
                versions = set(
                    marks.values_list("taxonomy_version", flat=True).distinct()
                )
                for version in versions | {TAXONOMY_VERSION}:
                    KnowledgeGapCoverageFailure.objects.get_or_create(
                        institution_id=institution_id,
                        month=month,
                        taxonomy_version=version,
                    )
                _, details = marks.delete()
                count = details.get(KnowledgeGapMark._meta.label, 0)
        # The per-scope transaction has committed; failed scopes add no counts.
        deleted += count
        stats.deleted_marks += count
        stats.processed_scopes += 1
        stats.affected_scopes += int(count > 0)
    return deleted
