from django.urls import path

from .views import CurrentUserView, LogoutView, TokenView

app_name = "accounts"

urlpatterns = [
    path("auth/token/", TokenView.as_view(), name="token"),
    path("auth/logout/", LogoutView.as_view(), name="logout"),
    path("me/", CurrentUserView.as_view(), name="me"),
]
