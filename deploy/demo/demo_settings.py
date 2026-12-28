"""Local demonstration settings. Mounted by compose.demo.yaml, never in the image.

The production validators run first. Only the names assigned at the end differ,
and every one of them needs this stack's private services and loopback origin.
"""

import os

import openai
import synthetic_provider
from demo_origins import HOST_PAGE_ORIGIN as HOST_PAGE_ORIGIN
from demo_origins import ORIGIN
from django.core.exceptions import ImproperlyConfigured

REQUIRED = {
    "CLARUS_DEMO": "synthetic-local-only",
    "DB_HOST": "postgres",
    "DB_NAME": "clarus_local",
    "DB_USER": "clarus_app",
    "DJANGO_ALLOWED_HOSTS": "localhost",
    "CLARUS_PUBLIC_BASE_URL": "https://localhost",
    "CLARUS_DOCUMENT_STORAGE": "filesystem",
    "OPENAI_API_KEY": synthetic_provider.API_KEY,
}
_different = sorted(
    name for name, value in REQUIRED.items() if os.environ.get(name) != value
)
if _different:
    raise ImproperlyConfigured(
        "Demonstration settings refused outside compose.demo.yaml: "
        + ", ".join(_different)
    )

# The refusal above must come first, so these imports cannot be at the top.
from config.settings.base import *  # noqa: E402, F403
from config.settings.production_common import production_settings  # noqa: E402

_configuration = production_settings(local=True)
# Celery resolves this environment value ahead of the Django setting.
os.environ["CELERY_BROKER_URL"] = _configuration["CELERY_BROKER_URL"]
globals().update(_configuration)

# Plain HTTP on loopback. The widget and invitation code accept an HTTP origin
# only with DEBUG, so the API process alone enables it (D50).
DEBUG = os.environ.get("CLARUS_DEMO_HTTP") == "1"
CLARUS_WIDGET_ALLOW_HTTP_LOOPBACK = DEBUG
DEFAULT_EXCEPTION_REPORTER = "demo_errors.DemoExceptionReporter"
CSRF_FAILURE_VIEW = "demo_errors.demo_csrf_failure"
CLARUS_PUBLIC_BASE_URL = ORIGIN
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False
# Browsers share localhost cookies across ports. Avoid other local projects.
SESSION_COOKIE_NAME = "clarus_demo_session"
CSRF_COOKIE_NAME = "clarus_demo_csrf"
MAILERS = {
    "default": {
        "BACKEND": "django.core.mail.backends.filebased.EmailBackend",
        "OPTIONS": {"file_path": "/tmp/clarus-demo-mail"},
    }
}

openai.OpenAI = synthetic_provider.SyntheticOpenAI
