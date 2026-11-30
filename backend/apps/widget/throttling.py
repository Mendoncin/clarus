from config.observability.throttling import (
    ObservedSimpleRateThrottle as SimpleRateThrottle,
)
from rest_framework.throttling import BaseThrottle


class WidgetSessionCreationThrottle(SimpleRateThrottle):
    scope = "widget_sessions"

    def get_cache_key(self, request, view):
        return self.cache_format % {
            "scope": self.scope,
            "ident": self.get_ident(request),
        }


class WidgetSessionAssistantThrottle(SimpleRateThrottle):
    scope = "widget_sessions_assistant"

    def get_cache_key(self, request, view):
        # URL resolver supplies a canonical UUID, preventing spelling variations.
        return self.cache_format % {
            "scope": self.scope,
            "ident": view.kwargs["public_id"],
        }


class _WidgetMessageBucket(SimpleRateThrottle):
    """Read-only admission snapshot; only the composite may commit a hit.

    Reuse DRF rates, cache keys, clock and success recording. Filter a fresh list
    so evaluating even expired entries cannot mutate a cached history in place.
    """

    def evaluate(self, request, view):
        if self.rate is None:
            return True
        self.key = self.get_cache_key(request, view)
        self.now = self.timer()
        self.history = [
            timestamp
            for timestamp in self.cache.get(self.key, [])
            if timestamp > self.now - self.duration
        ]
        allowed = len(self.history) < self.num_requests
        if not allowed:
            from config.observability.throttling import annotate_denial

            annotate_denial(request, self.scope)
        return allowed

    def record(self):
        if self.rate is not None:
            self.throttle_success()

    def wait(self):
        # With overfull histories (e.g. a lowered configured rate), wait until
        # enough entries expire, rather than reporting only the oldest entry.
        if self.num_requests and len(self.history) >= self.num_requests:
            return max(
                0, self.history[self.num_requests - 1] + self.duration - self.now
            )
        return super().wait()


class WidgetMessageIPThrottle(_WidgetMessageBucket):
    scope = "widget_messages_ip"

    def get_cache_key(self, request, view):
        return self.cache_format % {
            "scope": self.scope,
            "ident": self.get_ident(request),
        }


class WidgetMessageSessionThrottle(_WidgetMessageBucket):
    scope = "widget_messages_session"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": request.auth.pk}


class WidgetMessageAssistantThrottle(_WidgetMessageBucket):
    scope = "widget_messages_assistant"

    def get_cache_key(self, request, view):
        return self.cache_format % {
            "scope": self.scope,
            "ident": request.auth.assistant_id,
        }


class WidgetMessageThrottle(BaseThrottle):
    """Two-phase admission for the three POST budgets, approximate under races.

    A rejected request performs no writes, including no TTL refresh or cleanup.
    Cache read/modify/write operations across processes remain non-atomic.
    """

    def allow_request(self, request, view):
        buckets = [
            cls()
            for cls in (
                WidgetMessageSessionThrottle,
                WidgetMessageIPThrottle,
                WidgetMessageAssistantThrottle,
            )
        ]
        blocked = [bucket for bucket in buckets if not bucket.evaluate(request, view)]
        if blocked:
            self.retry_after = max(bucket.wait() for bucket in blocked)
            return False
        for bucket in buckets:
            bucket.record()
        return True

    def wait(self):
        return self.retry_after


class WidgetMessageReadThrottle(SimpleRateThrottle):
    scope = "widget_messages_read"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": request.auth.pk}


class WidgetFeedbackSessionThrottle(WidgetMessageSessionThrottle):
    scope = "widget_feedback_session"


class WidgetFeedbackIPThrottle(WidgetMessageIPThrottle):
    scope = "widget_feedback_ip"


class WidgetFeedbackThrottle(BaseThrottle):
    bucket_classes = (WidgetFeedbackSessionThrottle, WidgetFeedbackIPThrottle)

    def allow_request(self, request, view):
        buckets = [cls() for cls in self.bucket_classes]
        blocked = [bucket for bucket in buckets if not bucket.evaluate(request, view)]
        if blocked:
            self.retry_after = max(bucket.wait() for bucket in blocked)
            return False
        for bucket in buckets:
            bucket.record()
        return True

    def wait(self):
        return self.retry_after


class WidgetFeedbackAttemptSessionThrottle(WidgetFeedbackSessionThrottle):
    scope = "widget_feedback_attempts_session"


class WidgetFeedbackAttemptIPThrottle(WidgetFeedbackIPThrottle):
    scope = "widget_feedback_attempts_ip"


class WidgetFeedbackAttemptThrottle(WidgetFeedbackThrottle):
    bucket_classes = (
        WidgetFeedbackAttemptSessionThrottle,
        WidgetFeedbackAttemptIPThrottle,
    )
