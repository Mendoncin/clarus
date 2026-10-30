from rest_framework.throttling import SimpleRateThrottle


class WidgetSessionCreationThrottle(SimpleRateThrottle):
    scope = "widget_sessions"

    def get_cache_key(self, request, view):
        return self.cache_format % {
            "scope": self.scope,
            "ident": self.get_ident(request),
        }


class WidgetMessageIPThrottle(WidgetSessionCreationThrottle):
    scope = "widget_messages_ip"


class WidgetMessageSessionThrottle(SimpleRateThrottle):
    scope = "widget_messages_session"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": request.auth.pk}


class WidgetMessageAssistantThrottle(SimpleRateThrottle):
    scope = "widget_messages_assistant"

    def get_cache_key(self, request, view):
        return self.cache_format % {
            "scope": self.scope,
            "ident": request.auth.assistant_id,
        }
