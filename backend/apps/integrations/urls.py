from django.urls import path
from rest_framework.routers import SimpleRouter

from .views import (
    IntegrationConversationViewSet,
    IntegrationSessionView,
    IntegrationViewSet,
)

app_name = "integrations"
router = SimpleRouter()
router.register("integrations", IntegrationViewSet, basename="integration-admin")
router.register(
    "integration/conversations",
    IntegrationConversationViewSet,
    basename="integration-conversation",
)
urlpatterns = [
    path(
        "integration/sessions/",
        IntegrationSessionView.as_view(),
        name="session-exchange",
    ),
    *router.urls,
]
