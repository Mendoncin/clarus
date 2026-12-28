import os

from .base import *  # noqa: F403
from .production_common import production_settings
from .redis_transport import production_redis_tls

_configuration = production_settings()
if CLARUS_PROCESS_ROLE != "migrate":  # noqa: F405
    _tls = production_redis_tls(
        _configuration["CELERY_BROKER_URL"], _configuration["CACHE_URL"]
    )
    _configuration["CELERY_BROKER_USE_SSL"] = _tls
    _configuration["CACHES"]["default"]["OPTIONS"] = _tls.copy()
    _configuration["CELERY_BROKER_TRANSPORT_OPTIONS"] = {
        **CELERY_BROKER_TRANSPORT_OPTIONS,  # noqa: F405
        "global_keyprefix": "clarus:broker:",
    }
    # Celery resolves this environment override ahead of the Django setting.
    os.environ["CELERY_BROKER_URL"] = _configuration["CELERY_BROKER_URL"]
globals().update(_configuration)
