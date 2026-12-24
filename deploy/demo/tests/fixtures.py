"""Disposable container entry points for deterministic remediation probes."""

import base64
import os
import sys
import time
from urllib.parse import quote

from demo_origins import HOST_PAGE_ORIGIN, ORIGIN

if (
    os.environ.get("CLARUS_E1_FIXTURE") != "disposable-synthetic"
    or ORIGIN == "http://localhost:18080"
    or HOST_PAGE_ORIGIN == "http://localhost:18081"
):
    raise RuntimeError("E1 probes require disposable local origins.")

ENCODED_SECRET = "e1fixture-private:/+%&<>"


def web():
    import django

    django.setup()
    from config.urls import urlpatterns  # Django is initialized by demo_wsgi.
    from demo_wsgi import application
    from django.conf import settings
    from django.core.exceptions import SuspiciousOperation
    from django.http import Http404
    from django.urls import path

    def fault(request, kind):
        nested = {
            "values": [
                settings.SECRET_KEY,
                settings.CELERY_BROKER_URL,
                settings.DATABASES["default"]["PASSWORD"],
                settings.CACHES["default"]["LOCATION"],
                ENCODED_SECRET,
                quote(ENCODED_SECRET, safe=""),
                base64.b64encode(ENCODED_SECRET.encode()).decode(),
                request.META.get("HTTP_AUTHORIZATION"),
            ]
        }
        if kind == "missing":
            raise Http404(nested)
        if kind == "invalid":
            raise SuspiciousOperation(nested)
        try:
            raise RuntimeError(nested)
        except RuntimeError as error:
            raise RuntimeError("Outer controlled error") from error

    urlpatterns.insert(0, path("__e1-test__/<str:kind>/", fault))
    return application


def bootstrap_probe(identity, mode):
    import bootstrap

    prefix = bootstrap.STATE.parent / f"test-{identity}"
    prefix.with_suffix(".started").touch()
    seed = bootstrap.seed
    once = bootstrap.State.once

    def pause():
        prefix.with_suffix(".paused").touch()
        deadline = time.monotonic() + 60
        while not prefix.with_suffix(".release").exists():
            if time.monotonic() >= deadline:
                raise SystemExit("Test barrier expired.")
            time.sleep(0.1)

    def observed_seed(require_lock):
        prefix.with_suffix(".exclusive").touch()
        if mode == "before":
            pause()
        seed(require_lock)

    def observed_once(state, key, create):
        if mode == "pause" and key == "universidade/assistant":
            pause()
        if mode == "upload" and key == "universidade/matricula.txt":

            def after_upload():
                result = create()
                pause()
                return result

            return once(state, key, after_upload)
        return once(state, key, create)

    if mode == "timeout":
        bootstrap.LOCK_SECONDS = 2

    bootstrap.seed = observed_seed
    bootstrap.State.once = observed_once
    bootstrap.main()


if __name__ == "__main__":
    bootstrap_probe(*sys.argv[1:])
else:
    application = web()
