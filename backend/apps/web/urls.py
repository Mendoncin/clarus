from django.urls import path

from .activation import InvitationActivationView
from .views import BrowserLoginView, BrowserLogoutView, chat, panel

app_name = "web"
urlpatterns = [
    path("login/", BrowserLoginView.as_view(), name="login"),
    path("logout/", BrowserLogoutView.as_view(), name="logout"),
    path("chat/", chat, name="chat"),
    path("painel/", panel, name="panel"),
    path(
        "acesso/<str:uidb64>/<str:token>/",
        InvitationActivationView.as_view(),
        name="activate",
    ),
]
