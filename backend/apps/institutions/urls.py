from django.urls import path

from .analytics import InstitutionAnalyticsView
from .summary import InstitutionSummaryView

app_name = "institutions"
urlpatterns = [
    path("institution/summary/", InstitutionSummaryView.as_view(), name="summary"),
    path(
        "institution/analytics/", InstitutionAnalyticsView.as_view(), name="analytics"
    ),
]
