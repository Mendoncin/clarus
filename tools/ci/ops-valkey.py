"""Production ACL and TLS checks using only the three actual service identities."""

import os
import socket
import sys
from contextlib import contextmanager

import redis

tls = {
    "ssl_ca_certs": "/run/clarus/valkey-ca.pem",
    "ssl_cert_reqs": "required",
    "ssl_check_hostname": True,
    "socket_connect_timeout": 3,
    "socket_timeout": 3,
}
broker = redis.Redis.from_url(os.environ["CELERY_BROKER_URL"], **tls)
cache = redis.Redis.from_url(os.environ["CACHE_URL"], **tls)


@contextmanager
def rejected(error):
    try:
        yield
    except error:
        return
    raise AssertionError("Valkey accepted a forbidden operation")


if sys.argv[1:] == ["persisted"]:
    assert broker.llen("clarus:broker:lab") == 1
    assert cache.get("clarus:1:lab") == b"lab"
    print("Broker and cache AOF data survived restart")
else:
    for client, host, foreign in (
        (broker, "broker", "cache"),
        (cache, "cache", "broker"),
    ):
        params = client.connection_pool.connection_kwargs
        identity = {key: params[key] for key in ("username", "password")}
        assert client.ping()
        with rejected(redis.exceptions.NoPermissionError):
            client.config_get("maxmemory")
        with rejected(redis.exceptions.AuthenticationError):
            redis.Redis(host=foreign, ssl=True, **identity, **tls).ping()
        with rejected(redis.exceptions.AuthenticationError):
            redis.Redis(
                host=host, ssl=True, **(identity | {"password": "wrong"}), **tls
            ).ping()
        with rejected(redis.exceptions.ConnectionError):
            redis.Redis(
                host=socket.gethostbyname(host), ssl=True, **identity, **tls
            ).ping()
        with rejected(redis.exceptions.ConnectionError):
            redis.Redis(
                host=host,
                ssl=True,
                **identity,
                **(tls | {"ssl_ca_certs": "/etc/ssl/certs/ca-certificates.crt"}),
            ).ping()
        with rejected(redis.exceptions.ConnectionError):
            redis.Redis(host=host, socket_timeout=3, socket_connect_timeout=3).ping()
    with rejected(redis.exceptions.NoPermissionError):
        broker.lpush("clarus:1:foreign", "lab")
    with rejected(redis.exceptions.NoPermissionError):
        cache.set("clarus:broker:foreign", "lab")
    if broker.connection_pool.connection_kwargs["username"] == "worker":
        assert broker.hlen("clarus:broker:unacked") >= 0
        assert broker.zcard("clarus:broker:unacked_index") >= 0
        with broker.lock("clarus:broker:lab-lock", timeout=10, blocking_timeout=2):
            assert broker.exists("clarus:broker:lab-lock")
        assert not broker.exists("clarus:broker:lab-lock")
        print("Worker TLS, ACL and lock verified")
    else:
        with rejected(redis.exceptions.NoPermissionError):
            broker.hlen("clarus:broker:unacked")
        with rejected(redis.exceptions.NoPermissionError):
            broker.zcard("clarus:broker:unacked_index")
        with rejected(redis.exceptions.NoPermissionError):
            broker.get("clarus:broker:lab")
        assert broker.lpush("clarus:broker:lab", "lab") == 1
        assert cache.set("clarus:1:lab", "lab")
        print("Producer and throttle TLS, isolation, ACL, authentication verified")
