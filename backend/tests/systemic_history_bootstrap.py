"""Install P1 guards before the unchanged BK-022 correlation worker imports."""

import runpy

from .systemic_provider import install
from .systemic_support import manifest, preflight

install(manifest())
preflight()
from .observability_worker import app  # noqa: E402

# The historical body exercises correlation/retry, not remote control. Match
# the approved systemic worker isolation and avoid a shared pidbox binding.
app.conf.worker_enable_remote_control = False
runpy.run_module("celery", run_name="__main__")
