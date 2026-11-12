"""Explicit v5 contract; never aliases messages or response-level fallback."""

import re
from datetime import date

from django.db import DatabaseError
from django.utils import timezone
from drf_spectacular.extensions import OpenApiSerializerExtension
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import serializers
from rest_framework.response import Response

from .analytics import (
    AnalyticsFeedbackSerializer,
    InstitutionAnalyticsView,
    feedback_analytics,
)
from .cohort_reporting import report
from .monthly import PublicationUnavailable, analytics_month, bounds

STATES = (
    "interval",
    "estimate",
    "not_published",
    "not_consolidated",
    "withheld_by_policy",
    "insufficient_protected_evidence",
    "classification_unavailable",
)


class CoverageSerializer(serializers.Serializer):
    def validate(self, attrs):
        if "coverage_percent" in attrs and "coverage_scope" not in attrs:
            raise serializers.ValidationError(
                "coverage_scope is required with coverage_percent"
            )
        if (
            attrs.get("state") == "interval"
            and not {"coverage_percent", "coverage_scope"} <= attrs.keys()
        ):
            raise serializers.ValidationError("Intervals require qualified coverage")
        return attrs


class CoverageSchemaExtension(OpenApiSerializerExtension):
    target_class = CoverageSerializer
    match_subclasses = True

    def map_serializer(self, auto_schema, direction):
        schema = auto_schema._map_serializer(
            self.target, direction, bypass_extensions=True
        )
        # OpenAPI 3.0 equivalent of dependentRequired (a 3.1 keyword).
        schema["allOf"] = [
            {
                "oneOf": [
                    {"not": {"required": ["coverage_percent"]}},
                    {"required": ["coverage_percent", "coverage_scope"]},
                ]
            }
        ]
        return schema


class CohortVolumeSerializer(CoverageSerializer):
    state = serializers.ChoiceField(choices=STATES)
    lower = serializers.IntegerField(min_value=0, required=False)
    upper = serializers.IntegerField(min_value=0, required=False)
    coverage_percent = serializers.IntegerField(
        min_value=95, max_value=95, required=False
    )

    coverage_scope = serializers.ChoiceField(choices=["unconditional"], required=False)
    limited_utility = serializers.BooleanField(required=False)


class CohortIntensitySerializer(serializers.Serializer):
    state = serializers.ChoiceField(choices=STATES)
    one_question_bp = serializers.IntegerField(
        min_value=0, max_value=10000, required=False
    )
    two_to_four_bp = serializers.IntegerField(
        min_value=0, max_value=10000, required=False
    )
    five_plus_bp = serializers.IntegerField(
        min_value=0, max_value=10000, required=False
    )


class CohortUtilizationSerializer(serializers.Serializer):
    conversations_started = CohortVolumeSerializer()
    question_intensity = CohortIntensitySerializer()


class CohortFallbackSerializer(CoverageSerializer):
    state = serializers.ChoiceField(choices=STATES)
    lower_bp = serializers.IntegerField(min_value=0, max_value=10000, required=False)
    upper_bp = serializers.IntegerField(min_value=0, max_value=10000, required=False)
    coverage_percent = serializers.IntegerField(
        min_value=95, max_value=95, required=False
    )
    coverage_scope = serializers.ChoiceField(
        choices=["conditional_on_publication"],
        required=False,
        help_text="Required whenever coverage_percent is present. Independent H selection; defined true rate assumes at least one answered Conversation.",
    )

    width_bp = serializers.IntegerField(min_value=0, max_value=10000, required=False)


class CohortKnowledgeSerializer(serializers.Serializer):
    state = serializers.ChoiceField(choices=STATES)
    taxonomy_version = serializers.IntegerField()
    coverage = serializers.ChoiceField(choices=["partial"])
    # Publication deliberately disabled; no arbitrary category/string channel.
    themes = serializers.ListField(child=serializers.CharField(), max_length=0)


class InstitutionCohortAnalyticsSerializer(serializers.Serializer):
    definitions_version = serializers.IntegerField(min_value=5, max_value=5)
    cohort_month = serializers.RegexField(r"^[0-9]{4}-[0-9]{2}$")
    quarter = serializers.RegexField(r"^[0-9]{4}-Q[1-4]$")
    utilization = CohortUtilizationSerializer()
    conversation_fallback = CohortFallbackSerializer()
    knowledge_gaps = CohortKnowledgeSerializer()
    feedback_month = serializers.CharField()
    feedback_semantics = serializers.ChoiceField(
        choices=["current_state_by_created_at"]
    )
    feedback = AnalyticsFeedbackSerializer()


class InstitutionCohortAnalyticsView(InstitutionAnalyticsView):
    @extend_schema(
        parameters=[OpenApiParameter("month", str, pattern=r"^[0-9]{4}-[0-9]{2}$")],
        responses={
            200: InstitutionCohortAnalyticsSerializer,
            **{
                code: OpenApiResponse(description=description)
                for code, description in {
                    400: "Invalid, repeated, future or unsupported query parameters.",
                    401: "Authentication required.",
                    403: "Active institutional administrator required.",
                    404: "Month precedes calendar support.",
                    429: "Request limit exceeded.",
                    503: "Unavailable publication or inconsistent accounting evidence; no automatic repair.",
                }.items()
            },
        },
        description=(
            "Privacy boundary: differential privacy covers only protected H/F/T metrics with add/remove adjacency of one complete Conversation and eligible derived records, not an individual person or the whole platform. "
            "A person contributing k Conversations has a group-privacy bound degrading with k. Login, anonymous sessions, IP throttling and Widget limits do not reliably bound contributions per person. "
            "Feedback is exact, institution-scoped and outside differential privacy; comments and timestamps retain participation-correlation risk. No person-level bounding is implemented. F08 residual acceptance pending. "
            "D-N1(a): canonical Analytics definitions v5 at GET /api/institution/analytics/cohorts/. v4 is historical read-only; new v4 publications and reservations are permanently unavailable. Production release disabled. GET/HEAD only read. "
            "H: first-USER UTC cohort month, protected Conversations-started coverage interval and question-intensity proportions (basis points), not total Messages. "
            "F: calendar quarter containing month; percentage of answered Conversations with at least one deterministic fallback, derived from three monthly protected histograms. "
            "Missing inputs are unavailable, never zero. F coverage >=95% conditional on publication selected only by independent protected H (and public operational prerequisites). The 15 pp width is a probabilistic utility target, never a suppression rule. "
            "T: quarterly cohort themes blocked pending F05 classifier, domain and taxonomy approval. "
            "Feedback: separately authorized live current state by Feedback.created_at for feedback_month, outside the H/F/T differential privacy guarantee. "
            "One complete Conversation is the privacy unit, not a person. Protected H/F/T fields contain no raw counts, denominators, text or identities; Feedback counts and rates remain exact. "
            "W=7 elapsed days from first USER, end exclusive, plus one consolidation day. P2 is technically approved with exact H*F*T ceiling; production profile absent and gates closed. month only; unknown/repeated parameters rejected."
        ),
    )
    def get(self, request):
        if set(request.query_params) - {"month"} or any(
            len(v) != 1 for _, v in request.query_params.lists()
        ):
            raise serializers.ValidationError("Use only one month=YYYY-MM")
        value = request.query_params.get("month")
        try:
            if value is not None and not re.fullmatch(r"[0-9]{4}-[0-9]{2}", value):
                raise ValueError
            month = date.fromisoformat(value + "-01") if value is not None else None
        except ValueError:
            raise serializers.ValidationError("Invalid month") from None
        now = timezone.now()
        month = analytics_month(month, now=now)
        try:
            data = report(
                institution_id=request.user.institution_id, month=month, now=now
            )
            start, end = bounds(month)
            data.update(
                feedback_month=month.strftime("%Y-%m"),
                feedback_semantics="current_state_by_created_at",
                feedback=feedback_analytics(
                    institution_id=request.user.institution_id,
                    start=start,
                    end_exclusive=end,
                )["feedback"],
            )
            validated = InstitutionCohortAnalyticsSerializer(data=data)
            validated.is_valid(raise_exception=True)
        except (
            DatabaseError,
            ValueError,
            KeyError,
            TypeError,
            serializers.ValidationError,
        ):
            raise PublicationUnavailable() from None
        return Response(validated.data)
