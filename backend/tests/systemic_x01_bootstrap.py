"""Run the unchanged historical X-01 worker with P1 network/resource guards."""

import os
import runpy

from .systemic_provider import install
from .systemic_support import manifest, preflight

install(manifest())
preflight()
# The pinned historical module owns its existing SDK fake. systemic_settings
# would overwrite that fake during django.setup and erase its 2nd-batch fault.
os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings.test"
runpy.run_module("celery", run_name="__main__")
