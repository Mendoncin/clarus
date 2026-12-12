"""WSGI entry point that also serves static files, for the local demo only."""

from config.wsgi import application as clarus
from demo_errors import demo_not_found
from django.conf import settings
from django.contrib.staticfiles.handlers import StaticFilesHandler
from django.core.exceptions import SuspiciousOperation
from django.http import Http404
from django.views import debug

if settings.SETTINGS_MODULE != "demo_settings":
    raise RuntimeError("demo_wsgi requires the demonstration settings.")


class DemoStaticFiles(StaticFilesHandler):
    def serve(self, request):
        try:
            return super().serve(request)
        except SuspiciousOperation:
            # Django already refused the path. Answer 404 instead of a bare 500.
            raise Http404("Static file not found.") from None


# Django's technical 404 bypasses DEFAULT_EXCEPTION_REPORTER and renders the
# full request URL and exception reason. This WSGI entry point is demo-only.
debug.technical_404_response = demo_not_found

application = DemoStaticFiles(clarus)
