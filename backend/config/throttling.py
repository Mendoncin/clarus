from types import SimpleNamespace

from django.conf import settings
from rest_framework.exceptions import Throttled
from rest_framework.throttling import SimpleRateThrottle, UserRateThrottle

from config.observability.throttling import ObservedThrottleMixin
from config.rates import positive_rate


class ConversationMessageThrottle(ObservedThrottleMixin, UserRateThrottle):
    scope = "conversation_messages"


class ConversationFeedbackThrottle(ObservedThrottleMixin, UserRateThrottle):
    scope = "conversation_feedback"


class InstitutionAIThrottle(SimpleRateThrottle):
    """One sliding window across channels/users/Assistants; approximate under races."""

    scope = "institution_ai"

    def get_rate(self):
        return positive_rate(
            settings.CLARUS_INSTITUTION_AI_RATE,
            name="CLARUS_INSTITUTION_AI_RATE",
            required=settings.CLARUS_INSTITUTION_AI_REQUIRED,
        )

    def get_cache_key(self, request, view):
        return self.cache_format % {
            "scope": self.scope,
            "ident": request.institution_id,
        }


def enforce_institution_ai_limit(institution_id):
    # This value must come from an authorized persisted Conversation, never HTTP data.
    if type(institution_id) is not int or institution_id <= 0:
        raise ValueError("Institution scope must be a positive integer")
    throttle = InstitutionAIThrottle()
    if not throttle.allow_request(SimpleNamespace(institution_id=institution_id), None):
        from config.observability.events import emit

        emit(
            "throttle.denied",
            component="throttle",
            outcome="throttled",
            scope="institution_ai",
            institution_id=institution_id,
        )
        error = Throttled(wait=throttle.wait())
        error._clarus_recorded = True
        raise error
