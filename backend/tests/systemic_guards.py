"""Revalidate before Django's database lifecycle and every cache FLUSHDB."""

from functools import wraps

from django.core.cache.backends.redis import RedisCache

from .systemic_support import preflight, require

WORKERS = set()


class OwnedRedisCache(RedisCache):
    def clear(self):
        preflight()
        return super().clear()


def install_database_guards():
    from django.db.backends.postgresql.creation import DatabaseCreation
    from django.test import TransactionTestCase

    if getattr(DatabaseCreation, "_bk023_guard", False):
        return

    def guard(original):
        @wraps(original)
        def wrapped(*args, **kwargs):
            require(
                not any(w.poll() is None for w in WORKERS),
                "live worker before DB lifecycle",
            )
            m = preflight()
            if m.get("profile") == "r5-f07":
                from .systemic_r5 import BASE, TEST

                # Django lifecycle methods must never target a third database
                # just because an otherwise valid R5 manifest is installed.
                creation = args[0]
                configured = getattr(creation, "connection", None)
                if configured is not None:
                    require(
                        configured.settings_dict["NAME"] in {BASE, TEST},
                        "R5 lifecycle database identity",
                    )
            return original(*args, **kwargs)

        return wrapped

    DatabaseCreation.create_test_db = guard(DatabaseCreation.create_test_db)
    DatabaseCreation.destroy_test_db = guard(DatabaseCreation.destroy_test_db)
    TransactionTestCase._fixture_teardown = guard(TransactionTestCase._fixture_teardown)
    DatabaseCreation._bk023_guard = True
