"""Compose-only settings mounted outside the runtime image."""

import os
from hashlib import sha256
from types import SimpleNamespace

import openai
from config.settings.base import *  # noqa: F403
from config.settings.production_common import production_settings
from config.settings.redis_transport import production_redis_tls

_configuration = production_settings(local=True)
if os.environ.get("CLARUS_BK024_P4_TLS") == "1" and CLARUS_PROCESS_ROLE != "migrate":  # noqa: F405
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
elif CLARUS_PROCESS_ROLE != "migrate":  # noqa: F405
    os.environ["CELERY_BROKER_URL"] = _configuration["CELERY_BROKER_URL"]
globals().update(_configuration)


class LocalOpenAI:
    def __init__(self, *, api_key, **kwargs):
        if api_key != "clarus-local-fake-only":
            raise ValueError("Local provider requires the Compose test marker.")
        self.embeddings = SimpleNamespace(create=self.embed)
        self.responses = SimpleNamespace(create=self.respond)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    @staticmethod
    def embed(*, input, dimensions, **kwargs):
        data = []
        for index, text in enumerate(input):
            vector = [0.0] * dimensions
            bucket = int.from_bytes(sha256(text.encode()).digest()[:4], "big")
            vector[bucket % dimensions] = 1.0
            data.append(SimpleNamespace(index=index, embedding=vector))
        return SimpleNamespace(data=data)

    @staticmethod
    def respond(*, model, **kwargs):
        return SimpleNamespace(
            status="completed", output_text="Resposta sintética local.", model=model
        )


openai.OpenAI = LocalOpenAI
