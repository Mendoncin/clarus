from datetime import date
from fractions import Fraction
from types import SimpleNamespace

import pytest
from apps.institutions import cohort_accounting as accounting
from apps.institutions.cohort_privacy import MECHANISM, PARTITION, profile_from_dict
from apps.institutions.models import (
    AnalyticsCohortRelease,
    AnalyticsMonthlyPublication,
    AnalyticsPrivacyRelease,
)
from apps.institutions.monthly import next_month
from apps.institutions.privacy import profile_from_dict as v1_profile
from apps.institutions.privacy_accounting import reserve_release

from .cohort_privacy_fixtures import candidate
from .privacy_fixtures import test_profile as old_profile
from .test_institution_users_api import institution_env as institution_fixture

institution_env = institution_fixture
MONTH = date(2026, 10, 1)


def release(profile, month=MONTH, family="H", **extra):
    return SimpleNamespace(
        month=month,
        family=family,
        cohort_start=month,
        cohort_end=month,
        partition=PARTITION,
        mechanism=MECHANISM,
        profile=profile.as_dict(),
        profile_version=profile.version,
        profile_digest=profile.digest,
        charge_ratio=str(profile.cost(family)),
        protected_cells=[0] * {"H": 3, "F": 2, "T": 5}[family],
        **extra,
    )


@pytest.mark.parametrize("months", [24, 60, 120])
@pytest.mark.parametrize("name", ["P1", "P2", "P3"])
def test_long_horizon_parallel_cohorts_sequential_families(months, name):
    profile = profile_from_dict(candidate(name))
    history = []
    month = MONTH
    expected = profile.cost("H") * profile.cost("F") * profile.cost("T")
    for _ in range(months):
        history += [release(profile, month, f) for f in "HFT"]
        month = next_month(month)
    costs = [accounting.composed_cost(r.month, history) for r in history[::3]]
    assert set(costs) == {expected}
    assert expected <= profile.ceiling
    assert accounting.composed_cost(month, history) == 1


def test_v1_known_universal_coverage_unknown_is_blocker():
    profile = v1_profile(old_profile())
    old = SimpleNamespace(
        month=MONTH,
        legacy=False,
        profile=profile.as_dict(),
        profile_digest=profile.fingerprint,
        charge_ratio=str(profile.release_ratio),
    )
    for month in (date(2020, 1, 1), MONTH, date(2040, 1, 1)):
        assert accounting.composed_cost(month, [], [old]) == profile.release_ratio
    old.legacy = True
    old.profile = {}
    old.profile_digest = ""
    old.charge_ratio = "unknown"
    with pytest.raises(ValueError, match="Unknown legacy"):
        accounting.composed_cost(MONTH, [], [old])


@pytest.mark.django_db
def test_v1_blockers_bidirectional_and_no_profile_reset(institution_env, settings):
    a, b = institution_env
    profile = profile_from_dict(candidate())
    old = v1_profile(old_profile())
    AnalyticsPrivacyRelease.objects.create(
        institution=a.institution,
        month=MONTH,
        legacy=False,
        profile=old.as_dict(),
        profile_digest=old.fingerprint,
        charge_ratio=str(old.release_ratio),
    )
    assert not accounting.eligibility(
        institution_id=a.institution.pk,
        month=date(2027, 1, 1),
        family="H",
        profile=profile,
    )
    # Snapshot without accounting must also block; no repair/backfill invented.
    AnalyticsMonthlyPublication.objects.create(
        institution=b.institution,
        month=MONTH,
        definitions_version=3,
        policy_version="legacy",
        payload={},
    )
    assert not accounting.eligibility(
        institution_id=b.institution.pk, month=MONTH, family="H", profile=profile
    )
    data = vars(release(profile))
    AnalyticsCohortRelease.objects.create(institution=a.institution, **data)
    settings.CLARUS_ANALYTICS_PRIVACY_PROFILE = old_profile()
    assert (
        reserve_release(institution_id=a.institution.pk, month=date(2027, 1, 1)) is None
    )


@pytest.mark.django_db
def test_duplicate_profile_change_and_unchanged_ceiling(institution_env):
    a, _ = institution_env
    profile = profile_from_dict(candidate())
    row = release(profile)
    AnalyticsCohortRelease.objects.create(institution=a.institution, **vars(row))
    args = dict(institution_id=a.institution.pk, month=MONTH)
    assert not accounting.eligibility(**args, family="H", profile=profile)
    assert accounting.eligibility(**args, family="F", profile=profile)
    changed = candidate("P3")
    assert not accounting.eligibility(
        **args, family="F", profile=profile_from_dict(changed)
    )
    changed["effective_from"] = "2026-11-01"
    assert accounting.eligibility(
        institution_id=a.institution.pk,
        month=date(2026, 11, 1),
        family="H",
        profile=profile_from_dict(changed),
    )
    # Raising the new ceiling cannot authorize more same-cohort releases/profile.
    changed["ceiling_ratio"] = [100, 1]
    assert not accounting.eligibility(
        **args, family="T", profile=profile_from_dict(changed)
    )


def test_tampered_coverage_and_cost_rejected():
    profile = profile_from_dict(candidate())
    row = release(profile)
    row.cohort_start = date(2026, 9, 1)
    with pytest.raises(ValueError):
        accounting.composed_cost(MONTH, [row])
    row = release(profile)
    row.charge_ratio = str(Fraction(1))
    with pytest.raises(ValueError):
        accounting.composed_cost(MONTH, [row])
