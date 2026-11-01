from rest_framework.throttling import UserRateThrottle


class ConversationMessageThrottle(UserRateThrottle):
    scope = "conversation_messages"


class ConversationFeedbackThrottle(UserRateThrottle):
    scope = "conversation_feedback"
