"""Test-only settings. Import itself requires the owned environment and guards."""

import os

from .systemic_provider import install
from .systemic_support import manifest, preflight, require

require(
    manifest().get("profile") not in {"pg-only", "ci-pg", "r5-f07"},
    "systemic settings require proven Redis",
)

install(manifest())
preflight()

from config.settings.test import *  # noqa: E402,F403

OPENAI_API_KEY = "bk023-synthetic-only"
CELERY_BROKER_URL = os.environ["BK023_BROKER"]
CELERY_TASK_ALWAYS_EAGER = os.environ.get("BK023_EAGER") == "1"
CELERY_TASK_DEFAULT_QUEUE = os.environ.get("BK023_QUEUE", "bk023-unused")
CELERY_WORKER_ENABLE_REMOTE_CONTROL = False
CACHES = {
    "default": {
        "BACKEND": "tests.systemic_guards.OwnedRedisCache",
        "LOCATION": os.environ["BK023_CACHE"],
    }
}

from .systemic_guards import install_database_guards  # noqa: E402

install_database_guards()
