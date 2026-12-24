"""Settings used only by the image builder to collect static assets."""

from importlib.resources import files

INSTALLED_APPS = ["django.contrib.staticfiles"]
STATIC_URL = "/static/"
STATIC_ROOT = "/app/staticfiles"
STATICFILES_DIRS = [
    files(module) / "static"
    for module in ("django.contrib.admin", "rest_framework", "apps.web", "apps.widget")
]
