"""Explicit manual evaluation profile, requiring a provisioned dedicated database.

No migrations, database creation, Celery jobs or network operations on import.
The CLI independently verifies connection pins and a PostgreSQL database marker.
"""

import os
import tempfile
from pathlib import Path

from .base import *  # noqa: F403

SECRET_KEY = "django-insecure-synthetic-evaluation-only"
DEBUG = False
ALLOWED_HOSTS = []
CELERY_BROKER_URL = "memory://"
CELERY_TASK_ALWAYS_EAGER = False
CLARUS_EVALUATION_ONLY = True
MEDIA_ROOT = Path(
    os.environ.get("CLARUS_EVALUATION_MEDIA_ROOT")
    or Path(tempfile.gettempdir()) / "clarus-ai-evaluation-media"
)
FILE_UPLOAD_PERMISSIONS = 0o600
FILE_UPLOAD_DIRECTORY_PERMISSIONS = 0o700
