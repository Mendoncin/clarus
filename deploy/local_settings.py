"""Compose-only settings mounted outside the runtime image."""

from hashlib import sha256
from types import SimpleNamespace

import openai
from config.settings.production import *  # noqa: F403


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
