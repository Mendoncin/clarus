import pytest
from apps.accounts.models import User
from apps.institutions.models import Institution
from django.db import IntegrityError, transaction
from django.test import Client

from .test_institution_users_api import institution_env as institution_fixture

institution_env = institution_fixture

pytestmark = pytest.mark.django_db


def test_anonymous_login_redirect_and_admin_only_panel(institution_env):
    a, _ = institution_env
    browser = Client()
    assert browser.get("/painel/").url == "/login/?next=/painel/"
    browser.force_login(a.admin)
    page = browser.get("/painel/")
    assert page.status_code == 200
    assert (
        "A lista de usuários mostra o último login autorizado (last_login);"
        in page.content.decode()
    )
    assert (
        "Por privacidade, o painel não disponibiliza estatísticas de conversas individuais ou de atividade dos usuários."
        not in page.content.decode()
    )
    assert "summary-activity" not in page.content.decode()
    assert "script-src 'self'" in page["Content-Security-Policy"]
    assert "no-store" in page["Cache-Control"]
    assert "/painel/" in browser.get("/chat/").content.decode()
    assert browser.get("/admin/").status_code == 302
    browser.force_login(a.member)
    assert browser.get("/painel/").status_code == 403
    assert "/painel/" not in browser.get("/chat/").content.decode()
    assert browser.get("/admin/").status_code == 302
    browser.force_login(a.admin)
    Institution.objects.filter(pk=a.institution.pk).update(is_active=False)
    assert browser.get("/painel/").status_code == 403


@pytest.mark.parametrize("superuser", [False, True])
def test_internal_admin_remains_separate_and_global(institution_env, superuser):
    operator = User.objects.create_user(
        "operator@example.com", "password", is_staff=True, is_superuser=superuser
    )
    browser = Client()
    browser.force_login(operator)
    assert browser.get("/admin/").status_code == 200
    assert browser.get("/painel/").status_code == 403
    a, _ = institution_env
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.filter(pk=a.admin.pk).update(is_staff=True)
