from django.urls import path
from rest_framework.routers import SimpleRouter

from .views import (
    IntegrationSessionView,
    IntegrationViewSet,
    UUIDIntegrationConversationViewSet,
)

app_name = "integrations"
router = SimpleRouter()
router.register("integrations", IntegrationViewSet, basename="integration-admin")
router.register(
    "v2/integration/conversations",
    UUIDIntegrationConversationViewSet,
    basename="integration-v2-conversation",
)
urlpatterns = [
    path(
        "v2/integration/sessions/",
        IntegrationSessionView.as_view(),
        name="session-v2-exchange",
    ),
    *router.urls,
]
