import runpy
from pathlib import Path

import pytest
from django.core.exceptions import ImproperlyConfigured

from .test_deploy_runtime import RUNTIME_ENV


@pytest.mark.parametrize("value", ["bad", "-1", "1.5", ""])
def test_invalid_proxy_count(monkeypatch, value):
    monkeypatch.setenv("CLARUS_NUM_PROXIES", value)
    with pytest.raises(ImproperlyConfigured, match="CLARUS_NUM_PROXIES"):
        runpy.run_path(
            str(Path(__file__).resolve().parents[1] / "config/settings/base.py")
        )


@pytest.mark.parametrize("value,expected", [("0", 0), ("2", 2)])
def test_explicit_proxy_count(monkeypatch, value, expected):
    monkeypatch.setenv("CLARUS_NUM_PROXIES", value)
    assert (
        runpy.run_path(
            str(Path(__file__).resolve().parents[1] / "config/settings/base.py")
        )["REST_FRAMEWORK"]["NUM_PROXIES"]
        == expected
    )


@pytest.mark.parametrize("cache_url", [None, "", "   ", RUNTIME_ENV["CACHE_URL"]])
def test_production_cache_and_docs(monkeypatch, production_http_env, cache_url):
    monkeypatch.setenv("CLARUS_INSTITUTION_AI_RATE", "100/hour")
    monkeypatch.setenv("DJANGO_SECRET_KEY", "test-only")
    monkeypatch.setenv("MEDIA_ROOT", "/private/media")
    monkeypatch.setenv("CELERY_BROKER_URL", RUNTIME_ENV["CELERY_BROKER_URL"])
    monkeypatch.setenv("CLARUS_REDIS_CA_FILE", RUNTIME_ENV["CLARUS_REDIS_CA_FILE"])
    monkeypatch.setenv("OPENAI_API_KEY", "test-only")
    if cache_url is None:
        monkeypatch.delenv("CACHE_URL", raising=False)
    else:
        monkeypatch.setenv("CACHE_URL", cache_url)
    if not cache_url or not cache_url.strip():
        with pytest.raises(ImproperlyConfigured, match="CACHE_URL"):
            runpy.run_module("config.settings.production")
    else:
        config = runpy.run_module("config.settings.production")
        assert (
            config["CACHES"]["default"]["BACKEND"]
            == "django.core.cache.backends.redis.RedisCache"
        )
        assert config["CACHES"]["default"]["LOCATION"] == cache_url
        assert config["CELERY_BROKER_URL"] == RUNTIME_ENV["CELERY_BROKER_URL"]
        assert config["API_DOCS_ENABLED"] is False
