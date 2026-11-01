from rest_framework.routers import SimpleRouter

from .views import ConversationViewSet, FeedbackViewSet

app_name = "conversations"

router = SimpleRouter()
router.register("conversations", ConversationViewSet, basename="conversation")
router.register("feedback", FeedbackViewSet, basename="feedback")
urlpatterns = router.urls
