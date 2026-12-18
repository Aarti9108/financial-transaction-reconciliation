"""Exercise production boundaries without contacting a hosted service."""
import secrets

import pytest
from fastapi.testclient import TestClient
from redis.connection import SSLConnection
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend import auth, redis_store
from backend.database import build_engine, get_db
from backend.main import app as api
from backend.models import Base, User, Transaction, ReconciliationRun, ReconciliationResult
from backend.seed_demo import seed
from backend.web import create_app, PAGES


@pytest.fixture
def dist(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "test.js").write_text("export default 1")
    (tmp_path / "index.html").write_text("<html>Ledgerly</html>")
    (tmp_path / "favicon.ico").write_bytes(b"icon")
    return tmp_path


@pytest.fixture
def sessions(monkeypatch):
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine)

    def isolated():
        with factory() as db:
            yield db

    monkeypatch.setitem(api.dependency_overrides, get_db, isolated)
    yield factory
    engine.dispose()


def test_routing(dist, sessions):
    with TestClient(create_app(dist)) as client:
        for path in PAGES:
            assert client.get(path + "?run=1").text == "<html>Ledgerly</html>"
        assert client.get("/assets/test.js").text == "export default 1"
        assert client.get("/favicon.ico").content == b"icon"
        assert client.get("/healthz").json()["status"] == "ok"
        for prefix in ("", "/api"):
            assert client.get(prefix + "/health").json()["status"] == "healthy"
            assert client.get(prefix + "/auth/me").status_code == 401
        for path in ("/api/dashboard", "/api/unknown", "/api/assets/test.js", "/.env",
                     "/assets/missing.js", "/api/reports", "/frontend/dist/index.html"):
            response = client.get(path)
            assert response.status_code == 404
            assert "text/html" not in response.headers["content-type"]
        assert client.post("/api/missing").status_code == 404


def test_render_session_and_viewer(dist, sessions, monkeypatch):
    host = "ledgerly.example.org"
    origin = "https://" + host
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.setenv("RENDER_EXTERNAL_HOSTNAME", host)
    monkeypatch.setenv("COOKIE_SECURE", "1")
    monkeypatch.setattr(auth, "CORS_ORIGINS", [])
    password = secrets.token_urlsafe(32)
    credentials = dict(email="viewer@example.org", password=password)
    with sessions() as db:
        seed(db, auth.CreateUser(**credentials, role="VIEWER"))
    with TestClient(create_app(dist), base_url=origin) as client:
        assert client.get("/", headers={"Host": "other.example.org"}).status_code == 400
        client.headers.update({"Origin": origin, "X-Ledgerly": "1"})
        login = client.post("/api/auth/login", json=credentials)
        assert login.status_code == 200
        cookie = login.headers["set-cookie"].lower()
        assert all(k in cookie for k in ("__host-ledgerly=", "secure", "httponly", "samesite=strict", "path=/"))
        assert "domain=" not in cookie
        for headers in ({"Origin": "https://other.example.org"}, {"Origin": "http://" + host},
                        {"X-Ledgerly": "0"}):
            assert client.post("/api/auth/refresh", headers=headers).status_code == 403
        renewal = client.post("/api/auth/refresh")
        assert renewal.status_code == 200
        assert renewal.headers["set-cookie"] != login.headers["set-cookie"]
        bearer = {"Authorization": "Bearer " + renewal.json()["access_token"]}
        assert client.get("/api/analytics/summary", headers=bearer).status_code == 200
        assert client.get("/users", headers=bearer).status_code == 403
        assert client.post("/api/reconciliation-runs", headers=bearer,
                           json={"source_a_batch_id": 1, "source_b_batch_id": 2}).status_code == 403
        assert client.post("/api/auth/logout").status_code == 204
        assert client.get("/api/auth/me", headers=bearer).status_code == 401
        assert client.post("/api/auth/refresh").status_code == 401


def test_demo_empty_only(sessions):
    viewer = auth.CreateUser(email="viewer@example.org", password=secrets.token_hex(24), role="VIEWER")
    with sessions() as db:
        with pytest.raises(ValueError):
            seed(db, viewer.model_copy(update={"role": "ADMIN"}))
        seed(db, viewer)
        with pytest.raises(ValueError, match="not empty"):
            seed(db, viewer)
        assert db.scalars(select(User.role)).all() == ["VIEWER"]
        assert db.scalar(select(func.count()).select_from(Transaction)) == 23
        assert db.scalar(select(func.count()).select_from(ReconciliationResult)) == 12
        run = db.scalars(select(ReconciliationRun)).one()
        assert (run.matched_count, run.discrepancy_count) == (5, 7)


def test_cloud_clients_are_lazy_and_require_tls():
    url = "postgresql://demo@example.invalid/demo"
    with pytest.raises(RuntimeError, match="Invalid database"):
        build_engine("malformed", production=True)
    with pytest.raises(RuntimeError):
        build_engine(url, production=True)
    engine = build_engine(url + "?sslmode=require&channel_binding=require", production=True)
    assert engine.dialect.driver == "psycopg"
    assert engine.url.query["channel_binding"] == "require"
    assert engine.pool.size() == 3
    engine.dispose()
    with pytest.raises(RuntimeError):
        redis_store.build_client("redis://example.invalid", production=True)
    tls = "rediss://default:" + secrets.token_hex(16) + "@example.invalid:6379/0"
    with pytest.raises(RuntimeError):
        redis_store.build_client(tls + "?ssl_cert_reqs=none", production=True)
    pool = redis_store.build_client(tls, production=True).connection_pool
    assert pool.connection_class is SSLConnection
    assert pool.connection_kwargs["ssl_cert_reqs"] == "required"
    assert pool.connection_kwargs["ssl_check_hostname"] is True
    assert pool.max_connections == 8
