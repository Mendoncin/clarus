"""One-to-one C01 adapter: historical bytecode and assertions, own I/O only."""

import pytest
from django.db import connection

from . import test_f07_remediation as historical
from .systemic_c01 import C01Boundary
from .systemic_support import preflight, require

institution_env = historical.institution_env
authority = historical.authority
draws = historical.draws
enabled = historical.enabled
pilot = historical.pilot
external_checkpoint = historical.external_checkpoint
pytestmark = [pytest.mark.integration, pytest.mark.django_db(transaction=True)]


def test_C01_owned_dump_restore_keeps_authority_current(
    institution_env, authority, draws
):
    m = preflight()
    require(m.get("profile") == "r5-f07", "C01 adapter requires R5")
    boundary = C01Boundary(m, connection.settings_dict["NAME"])
    boundary.invoke(
        historical.test_C01_real_pg_dump_restore_keeps_authority_current,
        institution_env,
        authority,
        draws,
    )
    assert not boundary.creation_authorized
    assert {row["operation"] for row in boundary.events} >= {
        "dump",
        "create",
        "restore",
        "drop",
    }
