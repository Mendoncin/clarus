from django.urls import path

from .summary import InstitutionSummaryView

app_name = "institutions"
urlpatterns = [
    path("institution/summary/", InstitutionSummaryView.as_view(), name="summary")
]
