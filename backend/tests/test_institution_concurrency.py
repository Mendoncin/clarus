"""Deterministic PostgreSQL locks; stale actors, credential usability, races."""

from time import monotonic
from urllib.parse import urlsplit

import pytest
from apps.accounts.institution_services import (
    AdministrationConflict,
    update_institution_user,
)
from apps.accounts.invitations import invitation_url
from apps.accounts.models import User
from apps.institutions.models import Institution
from django.db import connection, transaction
from django.test import Client
from rest_framework.exceptions import PermissionDenied

from .test_document_processing_concurrency import _join, _start
from .test_institution_users_api import PASSWORD, URL, api_for
from .test_institution_users_api import institution_env as institution_fixture

institution_env = institution_fixture

pytestmark = pytest.mark.django_db(transaction=True)


def blocked_on(workers, table):
    """Observe the actual pg_locks dependency, without timing-based scheduling."""
    for worker in workers:
        assert worker.ready.wait(timeout=4)
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_backend_pid()")
        holder = cursor.fetchone()[0]
        deadline = monotonic() + 5
        while monotonic() < deadline:
            cursor.execute("SELECT pg_stat_clear_snapshot()")
            cursor.execute(
                "SELECT pid, query, pg_blocking_pids(pid) FROM pg_stat_activity WHERE pid = ANY(%s)",
                [[worker.pid for worker in workers]],
            )
            rows = cursor.fetchall()
            if len(rows) == len(workers) and all(blockers for _, _, blockers in rows):
                graph = {pid: set(blockers) for pid, _, blockers in rows}
                for pid, query, _ in rows:
                    assert (
                        query.upper().startswith("SELECT")
                        and "FOR UPDATE" in query.upper()
                        and table in query
                    )
                    pending, seen = [pid], set()
                    while pending:
                        current = pending.pop()
                        if current not in seen:
                            seen.add(current)
                            pending.extend(graph.get(current, set()) - seen)
                    assert holder in seen
                return
            for worker in workers:
                if worker.result.done():
                    worker.result.result()
                    pytest.fail("Operation bypassed the required lock")
            workers[0].done.wait(timeout=0.01)
    pytest.fail("Expected PostgreSQL parent/target row lock")


@pytest.mark.parametrize("change", [{"role": "member"}, {"is_active": False}])
def test_two_administrators_cannot_remove_each_other_concurrently(
    institution_env, change
):
    a, _ = institution_env
    User.objects.filter(pk=a.member.pk).update(role="admin")

    def update(actor, target):
        try:
            update_institution_user(
                institution_id=a.institution.pk,
                actor_id=actor,
                target_id=target,
                data=change,
            )
            return "updated"
        except PermissionDenied:
            return "denied"
        except AdministrationConflict:
            return "conflict"

    workers = []
    try:
        with transaction.atomic():
            Institution.objects.select_for_update().get(pk=a.institution.pk)
            workers = [
                _start(lambda: update(a.admin.pk, a.member.pk)),
                _start(lambda: update(a.member.pk, a.admin.pk)),
            ]
            blocked_on(workers, "institutions_institution")
    finally:
        results = [_join(worker) for worker in workers]
    assert results.count("updated") == 1
    remaining = User.objects.filter(
        institution=a.institution, is_active=True, role="admin"
    )
    assert any(user.has_usable_password() for user in remaining)


def test_actor_and_target_rechecked_after_waiting_on_parent(institution_env):
    a, _ = institution_env
    User.objects.filter(pk=a.member.pk).update(role="admin")
    worker = None

    def operation():
        try:
            return update_institution_user(
                institution_id=a.institution.pk,
                actor_id=a.member.pk,
                target_id=a.admin.pk,
                data={"role": "member"},
            )
        except PermissionDenied:
            return "denied"

    try:
        with transaction.atomic():
            Institution.objects.select_for_update().get(pk=a.institution.pk)
            worker = _start(operation)
            blocked_on([worker], "institutions_institution")
            # Same protocol inside a nested transaction; waiting request has stale role.
            update_institution_user(
                institution_id=a.institution.pk,
                actor_id=a.admin.pk,
                target_id=a.member.pk,
                data={"role": "member"},
            )
    finally:
        if worker:
            assert _join(worker) == "denied"
    a.admin.refresh_from_db()
    assert a.admin.role == "admin"


def test_invited_admin_cannot_replace_last_usable_admin_under_lock(institution_env):
    a, _ = institution_env
    User.objects.filter(pk=a.member.pk).update(role="admin")
    actor = User.objects.create_user(
        "invited-admin@example.com", institution=a.institution, role="admin"
    )
    worker = None

    def operation():
        try:
            update_institution_user(
                institution_id=a.institution.pk,
                actor_id=actor.pk,
                target_id=a.admin.pk,
                data={"is_active": False},
            )
            return "updated"
        except AdministrationConflict as error:
            return str(error.detail["code"])

    try:
        with transaction.atomic():
            Institution.objects.select_for_update().get(pk=a.institution.pk)
            worker = _start(operation)
            blocked_on([worker], "institutions_institution")
            # Target replacement changes while operation is waiting.
            update_institution_user(
                institution_id=a.institution.pk,
                actor_id=a.admin.pk,
                target_id=a.member.pk,
                data={"is_active": False},
            )
    finally:
        if worker:
            assert _join(worker) == "last_institution_admin"
    a.admin.refresh_from_db()
    assert a.admin.is_active


def test_duplicate_email_race_is_generic_and_leaves_one_account(
    institution_env, monkeypatch
):
    a, b = institution_env
    from threading import Barrier

    from apps.accounts.managers import UserManager

    original = UserManager.create_user
    barrier = Barrier(2)

    def synchronized(manager, *args, **kwargs):
        if kwargs.get("email") == "same@example.com":
            barrier.wait(timeout=5)
        return original(manager, *args, **kwargs)

    monkeypatch.setattr(UserManager, "create_user", synchronized)
    # Different Institutions intentionally avoid serializing on the same parent.
    clients = [api_for(a.admin), api_for(b.admin)]

    def create(client):
        return client.post(URL, {"email": "same@example.com"}, format="json")

    workers = [_start(lambda: create(clients[0])), _start(lambda: create(clients[1]))]
    results = [_join(worker) for worker in workers]
    assert sorted(response.status_code for response in results) == [201, 400]
    rejected = next(response for response in results if response.status_code == 400)
    assert rejected.json() == {
        "email": ["Não foi possível criar um usuário com este e-mail."]
    }
    assert User.objects.filter(email="same@example.com").count() == 1


def test_invitation_concurrent_redemption_only_one_password_commits(institution_env):
    a, _ = institution_env
    user = User.objects.create_user(
        "redeem@example.com", institution=a.institution, role="member"
    )
    original = urlsplit(invitation_url(user)).path
    clients = [Client(), Client()]
    paths = [client.get(original).url for client in clients]
    for client, path in zip(clients, paths):
        assert client.get(path).context["validlink"]
    workers = []
    try:
        with transaction.atomic():
            User.objects.select_for_update().get(pk=user.pk)
            workers = [
                _start(
                    lambda i=i: clients[i].post(
                        paths[i],
                        {
                            "new_password1": PASSWORD + str(i),
                            "new_password2": PASSWORD + str(i),
                        },
                    )
                )
                for i in range(2)
            ]
            blocked_on(workers, "accounts_user")
    finally:
        responses = [_join(worker) for worker in workers]
    assert sorted(response.status_code for response in responses) == [302, 400]
    winner = next(
        i for i, response in enumerate(responses) if response.status_code == 302
    )
    user.refresh_from_db()
    assert user.check_password(PASSWORD + str(winner))


def test_target_state_is_reread_after_waiting_on_institution(institution_env):
    a, _ = institution_env
    api = api_for(a.admin)
    worker = None
    try:
        with transaction.atomic():
            Institution.objects.select_for_update().get(pk=a.institution.pk)
            worker = _start(
                lambda: api.patch(
                    f"{URL}{a.member.pk}/",
                    {"first_name": "Profile after waiting"},
                    format="json",
                )
            )
            blocked_on([worker], "institutions_institution")
            update_institution_user(
                institution_id=a.institution.pk,
                actor_id=a.admin.pk,
                target_id=a.member.pk,
                data={"role": "admin", "is_active": False},
            )
    finally:
        response = _join(worker) if worker else None
    assert response.status_code == 200
    assert response.json()["role"] == "admin" and response.json()["is_active"] is False
    a.member.refresh_from_db()
    assert a.member.role == "admin" and not a.member.is_active
    assert a.member.first_name == "Profile after waiting"


@pytest.mark.parametrize("reactivate_before_save", [False, True])
def test_login_authenticated_before_deactivation_cannot_save_a_valid_stale_session(
    institution_env, monkeypatch, reactivate_before_save
):
    from threading import Event

    from apps.web.views import BrowserLoginView

    a, _ = institution_env
    checked, finish = Event(), Event()
    original = BrowserLoginView.form_valid

    def delayed_login(view, form):
        checked.set()  # Real AuthenticationForm has verified the old password/state.
        assert finish.wait(timeout=5)
        return original(view, form)

    monkeypatch.setattr(BrowserLoginView, "form_valid", delayed_login)
    browser = Client()
    worker = _start(
        lambda: browser.post(
            "/login/", {"username": a.member.email, "password": PASSWORD}
        )
    )
    try:
        assert checked.wait(timeout=5)
        for active in [False, True] if reactivate_before_save else [False]:
            update_institution_user(
                institution_id=a.institution.pk,
                actor_id=a.admin.pk,
                target_id=a.member.pk,
                data={"is_active": active},
            )
    finally:
        finish.set()
        response = _join(worker)
    assert response.status_code == 302
    if not reactivate_before_save:
        update_institution_user(
            institution_id=a.institution.pk,
            actor_id=a.admin.pk,
            target_id=a.member.pk,
            data={"is_active": True},
        )
    assert browser.get("/chat/").status_code == 302
    assert browser.get("/api/me/").status_code == 401


def test_pending_invitation_redemption_waits_and_rechecks_revocation(institution_env):
    a, _ = institution_env
    user = User.objects.create_user(
        "revoke-redeem@example.com", institution=a.institution, role="member"
    )
    browser = Client()
    confirmation = browser.get(urlsplit(invitation_url(user)).path).url
    worker = None
    try:
        with transaction.atomic():
            # The same parent -> target ordering as institutional administration.
            Institution.objects.select_for_update().get(pk=a.institution.pk)
            User.objects.select_for_update().get(pk=user.pk)
            worker = _start(
                lambda: browser.post(
                    confirmation, {"new_password1": PASSWORD, "new_password2": PASSWORD}
                )
            )
            blocked_on([worker], "accounts_user")
            for active in (False, True):
                update_institution_user(
                    institution_id=a.institution.pk,
                    actor_id=a.admin.pk,
                    target_id=user.pk,
                    data={"is_active": active},
                )
    finally:
        response = _join(worker) if worker else None
    assert response.status_code == 400
    user.refresh_from_db()
    assert user.is_active and not user.has_usable_password()


def test_token_issuance_rechecks_security_state_after_waiting_on_target(
    institution_env,
):
    a, _ = institution_env
    browser = Client()
    worker = None
    try:
        with transaction.atomic():
            Institution.objects.select_for_update().get(pk=a.institution.pk)
            User.objects.select_for_update().get(pk=a.member.pk)
            worker = _start(
                lambda: browser.post(
                    "/api/auth/token/", {"email": a.member.email, "password": PASSWORD}
                )
            )
            blocked_on([worker], "accounts_user")
            for active in (False, True):
                update_institution_user(
                    institution_id=a.institution.pk,
                    actor_id=a.admin.pk,
                    target_id=a.member.pk,
                    data={"is_active": active},
                )
    finally:
        response = _join(worker) if worker else None
    assert response.status_code == 400
    from rest_framework.authtoken.models import Token

    assert not Token.objects.filter(user=a.member).exists()
    assert (
        browser.post(
            "/api/auth/token/", {"email": a.member.email, "password": PASSWORD}
        ).status_code
        == 200
    )


def test_internal_admin_save_waits_and_preserves_current_revocation(institution_env):
    from apps.accounts.admin import AccountAdmin
    from django.contrib import admin

    a, _ = institution_env
    stale = User.objects.get(pk=a.member.pk)
    worker = None
    try:
        with transaction.atomic():
            Institution.objects.select_for_update().get(pk=a.institution.pk)
            User.objects.select_for_update().get(pk=stale.pk)
            worker = _start(
                lambda: AccountAdmin(User, admin.site).save_model(
                    None, stale, None, change=True
                )
            )
            blocked_on([worker], "accounts_user")
            for active in (False, True):
                update_institution_user(
                    institution_id=a.institution.pk,
                    actor_id=a.admin.pk,
                    target_id=stale.pk,
                    data={"is_active": active},
                )
            current = User.objects.get(pk=stale.pk)
            marker = current.session_revocation_id
            current.set_password(PASSWORD + "changed")
            current.save(update_fields=["password"])
    finally:
        if worker:
            _join(worker)
    current.refresh_from_db()
    assert current.session_revocation_id == marker and marker is not None
    assert current.check_password(PASSWORD + "changed")
