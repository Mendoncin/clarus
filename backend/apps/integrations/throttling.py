"""Trusted identities and BK-015's read-only admission / deferred accounting."""

from config.observability.throttling import (
    ObservedSimpleRateThrottle as SimpleRateThrottle,
)
from rest_framework.throttling import BaseThrottle

# Preserve the approved BK-015 snapshot and boundary behavior without changing
# Widget policies. This helper does no accounting until record() is called.
from apps.widget.throttling import _WidgetMessageBucket

from .credentials import digest


class ExchangeCredentialBucket(_WidgetMessageBucket):
    scope = "integration_exchange_credential"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": request.auth.pk}


class ExchangeIPBucket(_WidgetMessageBucket):
    scope = "integration_exchange_ip"

    def get_cache_key(self, request, view):
        return self.cache_format % {
            "scope": self.scope,
            "ident": self.get_ident(request),
        }


class MessageSessionBucket(_WidgetMessageBucket):
    scope = "integration_messages_session"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": request.auth.pk}


class MessageIdentityBucket(_WidgetMessageBucket):
    scope = "integration_messages_identity"

    def get_cache_key(self, request, view):
        # Keep external identities out of cache keys as well as logs.
        identity = (
            f"{request.auth.integration_id}:{digest(request.auth.external_user_id)}"
        )
        return self.cache_format % {"scope": self.scope, "ident": identity}


class MessageAssistantBucket(_WidgetMessageBucket):
    scope = "integration_messages_assistant"

    def get_cache_key(self, request, view):
        return self.cache_format % {
            "scope": self.scope,
            "ident": request.auth.assistant_id,
        }


class ExchangeThrottle(BaseThrottle):
    bucket_classes = (ExchangeCredentialBucket, ExchangeIPBucket)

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


class MessageThrottle(ExchangeThrottle):
    bucket_classes = (
        MessageSessionBucket,
        MessageIdentityBucket,
        MessageAssistantBucket,
    )


class ConversationSessionBucket(MessageSessionBucket):
    scope = "integration_conversations_session"


class ConversationIdentityBucket(MessageIdentityBucket):
    scope = "integration_conversations_identity"


class ConversationCreationThrottle(ExchangeThrottle):
    bucket_classes = (ConversationSessionBucket, ConversationIdentityBucket)


class MessageAttemptSessionBucket(MessageSessionBucket):
    scope = "integration_message_attempts_session"


class MessageAttemptIPBucket(ExchangeIPBucket):
    scope = "integration_message_attempts_ip"


class MessageAttemptThrottle(ExchangeThrottle):
    bucket_classes = (MessageAttemptSessionBucket, MessageAttemptIPBucket)


class MessageReadThrottle(SimpleRateThrottle):
    scope = "integration_messages_read"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": request.auth.pk}


class FeedbackSessionThrottle(MessageReadThrottle):
    scope = "integration_feedback_session"


class FeedbackAttemptThrottle(FeedbackSessionThrottle):
    scope = "integration_feedback_attempts_session"
