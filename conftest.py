"""Set isolated configuration before pytest imports any application module."""
import os
import secrets
import pytest

os.environ.update(
    PYTHON_DOTENV_DISABLED="1",
    DATABASE_URL="sqlite://",
    JWT_SECRET_KEY=secrets.token_urlsafe(48),
    JWT_EXPIRE_MINUTES="30",
    CORS_ORIGINS="https://frontend.example.org",
    REDIS_URL="redis://127.0.0.1:1/0",
    REDIS_PREFIX="isolated-tests",
)


@pytest.fixture(autouse=True)
def redis_client(monkeypatch):
    import fakeredis
    from backend import redis_store

    with fakeredis.FakeRedis() as store:
        monkeypatch.setattr(redis_store, "client", store)
        yield store
