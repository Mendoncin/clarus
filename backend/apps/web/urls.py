from django.urls import path

from .views import BrowserLoginView, BrowserLogoutView, chat

app_name = "web"
urlpatterns = [
    path("login/", BrowserLoginView.as_view(), name="login"),
    path("logout/", BrowserLogoutView.as_view(), name="logout"),
    path("chat/", chat, name="chat"),
]
