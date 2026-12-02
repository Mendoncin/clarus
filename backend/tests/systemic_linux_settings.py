"""S-43 only: same runtime contracts, disposable internal Docker endpoints."""

import os

from .systemic_provider import install
from .systemic_support import manifest, preflight

install(manifest())
preflight()

from config.settings.test import *  # noqa: E402,F403

OPENAI_API_KEY = "bk023-synthetic-only"
ALLOWED_HOSTS = ["testserver"]
CELERY_BROKER_URL = os.environ["BK023_BROKER"]
CELERY_TASK_ALWAYS_EAGER = False
CELERY_TASK_DEFAULT_QUEUE = os.environ["BK023_QUEUE"]
CELERY_WORKER_ENABLE_REMOTE_CONTROL = False
# All participants use this test-only value; production visibility is untouched.
CELERY_BROKER_TRANSPORT_OPTIONS = {
    **CELERY_BROKER_TRANSPORT_OPTIONS,  # noqa: F405
    "visibility_timeout": 20,
}  # noqa: F405
CELERY_VISIBILITY_TIMEOUT = 20
CELERY_RESULT_BACKEND_TRANSPORT_OPTIONS = {"visibility_timeout": 20}
CACHES = {
    "default": {
        "BACKEND": "tests.systemic_guards.OwnedRedisCache",
        "LOCATION": os.environ["BK023_CACHE"],
    }
}

from .systemic_guards import install_database_guards  # noqa: E402

install_database_guards()
