from django.urls import include, path
from rest_framework.routers import SimpleRouter

from .institution_views import InstitutionUserViewSet
from .views import CurrentUserView, LogoutView, TokenView

app_name = "accounts"

router = SimpleRouter()
router.register(
    "institution/users", InstitutionUserViewSet, basename="institution-users"
)

urlpatterns = [
    path("", include(router.urls)),
    path("auth/token/", TokenView.as_view(), name="token"),
    path("auth/logout/", LogoutView.as_view(), name="logout"),
    path("me/", CurrentUserView.as_view(), name="me"),
]
