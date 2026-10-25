from rest_framework.routers import SimpleRouter

from .views import AssistantViewSet

app_name = "assistants"

router = SimpleRouter()
router.register("assistants", AssistantViewSet, basename="assistant")
urlpatterns = router.urls
