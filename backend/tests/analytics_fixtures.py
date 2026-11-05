"""Historical Institutions and explicit publication for Analytics tests only."""

from datetime import UTC, date, datetime

import pytest
from apps.institutions import monthly
from apps.institutions.models import Institution

from .test_institution_analytics import REPORT_NOW


@pytest.fixture(autouse=True)
def institution_history(request):
    # Account/Admin fixtures retain their actual clock. Only Analytics suites
    # importing this fixture represent Institutions already present in September.
    if "institution_env" in request.fixturenames:
        for tenant in request.getfixturevalue("institution_env"):
            tenant.institution.created_at = datetime(2026, 9, 1, tzinfo=UTC)
            Institution.objects.filter(pk=tenant.institution.pk).update(
                created_at=tenant.institution.created_at
            )


def publish(tenant, *, month=date(2026, 10, 1), now=REPORT_NOW):
    """Explicit internal action; calling metrics()/GET never creates a release."""
    return monthly.publish_month(
        institution_id=tenant.institution.pk, month=month, now=now
    )
