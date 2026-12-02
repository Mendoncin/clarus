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
            preflight()
            return original(*args, **kwargs)

        return wrapped

    DatabaseCreation.create_test_db = guard(DatabaseCreation.create_test_db)
    DatabaseCreation.destroy_test_db = guard(DatabaseCreation.destroy_test_db)
    TransactionTestCase._fixture_teardown = guard(TransactionTestCase._fixture_teardown)
    DatabaseCreation._bk023_guard = True
