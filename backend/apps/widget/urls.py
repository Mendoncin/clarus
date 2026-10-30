from django.urls import path

from .views import WidgetMessagesView, WidgetSessionView, frame

app_name = "widget"
urlpatterns = [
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
