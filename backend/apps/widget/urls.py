from django.urls import path

from .views import WidgetFeedbackView, WidgetMessagesView, WidgetSessionView, frame

app_name = "widget"
urlpatterns = [
    path(
        "api/widget/<uuid:public_id>/messages/<str:message_id>/feedback/",
        WidgetFeedbackView.as_view(),
        name="feedback",
    ),
    path("widget/<uuid:public_id>/", frame, name="frame"),
    path(
        "api/widget/<uuid:public_id>/sessions/",
        WidgetSessionView.as_view(),
        name="sessions",
    ),
    path(
        "api/widget/<uuid:public_id>/messages/",
        WidgetMessagesView.as_view(),
        name="messages",
    ),
]
