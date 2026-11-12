from django.urls import path

from .analytics import InstitutionAnalyticsView
from .cohort_api import InstitutionCohortAnalyticsView
from .summary import InstitutionSummaryView

app_name = "institutions"
urlpatterns = [
    path(
        "institution/analytics/cohorts/",
        InstitutionCohortAnalyticsView.as_view(),
        name="cohort-analytics",
    ),
    path("institution/summary/", InstitutionSummaryView.as_view(), name="summary"),
    path(
        "institution/analytics/", InstitutionAnalyticsView.as_view(), name="analytics"
    ),
]
