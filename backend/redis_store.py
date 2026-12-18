"""Shared Redis connection, versioned analytics cache and atomic login reservations."""
import hashlib
import hmac
import json
import logging
import os
import secrets
from math import ceil
from threading import Lock
from urllib.parse import urlsplit

from fastapi import HTTPException
from pydantic import TypeAdapter, ValidationError
from redis import Redis, RedisError
from redis.backoff import NoBackoff
from redis.retry import Retry

from backend.schemas import DashboardSummary, RunAnalytics, DailyTrend, TransactionGroup

logger = logging.getLogger(__name__)
PREFIX = (os.getenv("REDIS_PREFIX") or "financial-reconciliation") + ":v1"


def build_client(url, *, production=False):
    try:
        parsed = urlsplit(url)
        if production and (parsed.scheme != "rediss" or not parsed.hostname
                           or not parsed.password or parsed.query):
            raise ValueError
        tls = parsed.scheme == "rediss"
        return Redis.from_url(
            url, max_connections=8, health_check_interval=30,
            socket_connect_timeout=5 if tls else 0.5,
            socket_timeout=3 if tls else 0.5, retry=Retry(NoBackoff(), 0),
            **({"ssl_cert_reqs": "required", "ssl_check_hostname": True} if tls else {}),
        )
    except (ValueError, TypeError):
        raise RuntimeError("Invalid Redis configuration.") from None


client = build_client(os.getenv("REDIS_URL") or "redis://127.0.0.1:6379/0",
                      production=os.getenv("RENDER") == "true")


def available():
    try:
        return bool(client.ping())
    except RedisError:
        return False


# All business roles see the same data. Only validated response fields are stored.
CACHES = {
    "summary": (TypeAdapter(DashboardSummary), 30),
    "run": (TypeAdapter(RunAnalytics), 300),
    "trends": (TypeAdapter(list[DailyTrend]), 60),
    "transactions": (TypeAdapter(list[TransactionGroup]), 60),
}


def generation_key(group):
    return f"{PREFIX}:analytics:{group}:generation"


_pending = set()
_guard = Lock()


def invalidate(*groups):
    # In-flight readers can only refill the old generation, which expires naturally.
    with _guard:
        _pending.update(groups)
        if _pending:
            try:
                client.mset({generation_key(group): secrets.token_hex(16) for group in _pending})
            except RedisError:
                logger.warning("Analytics invalidation unavailable")
                return False
            _pending.clear()
    return True


def cached(group, params, compute):
    # Retry missed invalidations on recovery before reusing any cached values.
    if _pending and not invalidate():
        return compute()
    adapter, ttl = CACHES[group]
    try:
        version_key = generation_key(group)
        version = client.get(version_key)
        if version is None:
            client.set(version_key, secrets.token_hex(16), nx=True)
            version = client.get(version_key)
        if version is None:
            return compute()
        digest = hashlib.sha256(json.dumps(params, default=str).encode()).hexdigest()
        key = f"{PREFIX}:analytics:{group}:{version.decode()}:{digest}"
        value = client.get(key)
        if value is not None:
            try:
                return adapter.validate_json(value)
            except ValidationError:
                logger.warning("Invalid analytics cache entry")
    except (RedisError, UnicodeError):
        return compute()

    result = adapter.validate_python(compute())
    try:
        client.set(key, adapter.dump_json(result), ex=ttl)
    except RedisError:
        logger.warning("Analytics cache fill unavailable")
    return result


# Check both limits before recording either attempt. Random members ensure a late
# successful login cannot remove a different request's reservation after expiry.
RESERVE = """
local wait = 0
for i, key in ipairs(KEYS) do
    if redis.call('SCARD', key) >= tonumber(ARGV[i]) then
        wait = math.max(wait, 1, redis.call('PTTL', key))
    end
end
if wait > 0 then return wait end
for _, key in ipairs(KEYS) do
    redis.call('SADD', key, ARGV[4])
    if redis.call('PTTL', key) < 0 then redis.call('EXPIRE', key, ARGV[3]) end
end
return 0
"""

RELEASE = """
for _, key in ipairs(KEYS) do redis.call('SREM', key, ARGV[1]) end
return 1
"""


class LoginThrottle:
    WINDOW = 300

    def __init__(self, connection=None):
        self.connection = connection

    def _execute(self, script, keys, *args):
        try:
            store = self.connection if self.connection is not None else client
            return store.eval(script, len(keys), *keys, *args)
        except RedisError:
            logger.warning("Login throttling unavailable")
            raise HTTPException(503, "Login temporarily unavailable.", headers={"Retry-After": "5"}) from None

    def reserve(self, email, peer):
        keys = []
        for kind, value in (("account", email), ("peer", peer)):
            digest = hmac.digest(os.environ["JWT_SECRET_KEY"].encode(),
                                 f"login:{kind}:{value}".encode(), "sha256").hex()
            keys.append(f"{PREFIX}:{{login}}:{kind}:{digest}")
        attempt = secrets.token_hex(16)
        wait = self._execute(RESERVE, keys, 5, 30, self.WINDOW, attempt)
        if wait:
            raise HTTPException(429, "Too many login attempts.",
                                headers={"Retry-After": str(ceil(wait / 1000))})
        return keys, attempt

    def release(self, reservation):
        keys, attempt = reservation
        self._execute(RELEASE, keys, attempt)
