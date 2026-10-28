from rest_framework.throttling import UserRateThrottle


class ConversationMessageThrottle(UserRateThrottle):
    scope = "conversation_messages"
