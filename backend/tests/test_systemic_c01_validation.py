"""B1 real-resource validation before enabling any F07 database identity.

This exercises the boundary using test_bk023, not the historical C01 body.
The latter is run only after B1 and B2, with a one-to-one R5 adapter.
"""

import subprocess

import pytest
from apps.institutions.models import Institution
from django.db import connection

from .systemic_c01 import C01Boundary, GuardedAdmin
from .systemic_support import preflight

pytestmark = [pytest.mark.integration, pytest.mark.django_db(transaction=True)]


@pytest.mark.parametrize("finish", ["success", "failure", "timeout"])
def test_B1_real_owned_boundary_and_cleanup(finish):
    m = preflight()
    assert m["profile"] == "pg-only"
    assert connection.settings_dict["NAME"] == "test_bk023"
    boundary = C01Boundary(m, connection.settings_dict["NAME"])
    institution = Institution.objects.create(name="Before dump", slug="c01-b1")
    boundary.prepare()
    try:
        dump = boundary.run_owned(
            boundary.command("dump"), capture_output=True, check=True, timeout=45
        ).stdout
        institution.name = "After dump"
        institution.save(update_fields=["name"])
        with GuardedAdmin(boundary, boundary._connect("postgres")) as admin:
            admin.execute(
                boundary.sql.SQL("CREATE DATABASE {}").format(
                    boundary.sql.Identifier(boundary.clone)
                )
            )
        if finish == "timeout":
            raise subprocess.TimeoutExpired("owned restore injection", 60)
        boundary.run_owned(
            boundary.command("restore"),
            input=dump,
            capture_output=True,
            check=True,
            timeout=60,
        )
        with boundary._connect(boundary.clone) as restored:
            assert restored.execute(
                "SELECT name FROM institutions_institution WHERE id=%s",
                (institution.pk,),
            ).fetchone() == ("Before dump",)
        institution.refresh_from_db()
        assert institution.name == "After dump"
        if finish == "failure":
            raise AssertionError("intentional failure after real restore")
    except (AssertionError, subprocess.TimeoutExpired) as error:
        if finish == "success":
            raise
        if finish == "failure":
            assert str(error) == "intentional failure after real restore"
        else:
            assert isinstance(error, subprocess.TimeoutExpired)
    finally:
        boundary.close()
    with boundary._connect("postgres") as admin:
        assert boundary._database(admin, boundary.clone) is None
    assert not boundary.creation_authorized
