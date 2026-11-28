"""Optional dedicated Redis probes: never point this at a shared/live cache."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from django.core.cache import cache
from django.test import override_settings

pytestmark = pytest.mark.integration


def test_redis_institution_bucket_shared_between_processes():
    url = os.environ.get("CLARUS_SECURITY_TEST_CACHE_URL")
    if not url:
        pytest.skip("Dedicated CLARUS_SECURITY_TEST_CACHE_URL is not configured")
    # Namespace plus disposable Redis database required by the invocation contract.
    configured = {
        "default": {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": url,
            "KEY_PREFIX": "bk021-security-test",
        }
    }
    env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1])}
    code = """
import sys, django
django.setup()
from django.conf import settings
from django.test import override_settings
from rest_framework.exceptions import Throttled
from rest_framework.throttling import SimpleRateThrottle
from config.throttling import enforce_institution_ai_limit
SimpleRateThrottle.timer = staticmethod(lambda: float(sys.argv[2]))
with override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": sys.argv[1], "KEY_PREFIX": "bk021-security-test"}}, CLARUS_INSTITUTION_AI_RATE="1/hour"):
    try:
        enforce_institution_ai_limit(int(sys.argv[3]))
    except Throttled:
        print("BLOCKED")
    else:
        print("ADMITTED")
"""
    with override_settings(CACHES=configured):
        cache.clear()
        try:
            for institution, now, expected in [
                (17, 1000, "ADMITTED"),
                (17, 1001, "BLOCKED"),
                (18, 1001, "ADMITTED"),
                (17, 4600, "ADMITTED"),
            ]:
                result = subprocess.run(
                    [sys.executable, "-c", code, url, str(now), str(institution)],
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                assert result.returncode == 0, result.stderr
                assert result.stdout.strip() == expected
        finally:
            cache.clear()
