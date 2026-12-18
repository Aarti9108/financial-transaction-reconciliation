import logging
import secrets
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier

import jwt
import pytest
import fakeredis
from redis.exceptions import ConnectionError as RedisConnectionError
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend import auth
from backend.create_admin import bootstrap
from backend.main import app, get_db
from backend.models import Base, User


@pytest.fixture(scope="module")
def password():
    return secrets.token_urlsafe(32)


@pytest.fixture(scope="module")
def password_hash(password):
    return auth.hasher.hash(password)


@pytest.fixture
def sessions(monkeypatch, password_hash):
    monkeypatch.setattr(auth, "login_throttle", auth.LoginThrottle())
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine)
    with factory.begin() as db:
        for role in ("ADMIN", "ANALYST", "VIEWER"):
            db.add(User(email=f"{role.lower()}@example.org", role=role, password_hash=password_hash))

    def isolated_db():
        with factory() as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, isolated_db)
    yield factory
    engine.dispose()


@pytest.fixture
def client(sessions):
    with TestClient(app) as api:
        yield api


def login(client, email, password):
    return client.post("/auth/login", json={"email": email, "password": password})


def headers(sessions, role):
    with sessions() as db:
        user = db.scalar(select(User).where(User.role == role))
        return {"Authorization": "Bearer " + auth.issue_token(user)}


def test_login_current_user_and_no_secret_disclosure(client, password, caplog):
    caplog.set_level(logging.INFO)
    response = login(client, "ADMIN@example.org", password)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    data = response.json()
    assert data["token_type"] == "bearer" and data["expires_in"] == 1800
    token = data["access_token"]
    me = client.get("/auth/me", headers={"Authorization": "Bearer " + token})
    assert me.status_code == 200
    assert set(me.json()) == {"id", "email", "role", "is_active", "created_at"}
    assert me.json()["role"] == "ADMIN"
    assert token not in caplog.text and password not in caplog.text


def test_invalid_login_and_request_errors_are_sanitized(client, password, caplog):
    wrong = secrets.token_urlsafe(24)
    rejected = login(client, "admin@example.org", wrong)
    unknown = login(client, "unknown@example.org", password)
    assert rejected.status_code == unknown.status_code == 401
    assert rejected.json() == unknown.json()
    assert rejected.headers["www-authenticate"] == "Bearer"
    malformed = login(client, "invalid", password * 7)
    assert malformed.status_code == 422
    for text in (caplog.text, malformed.text, rejected.text):
        assert password not in text and wrong not in text and "admin@example.org" not in text


def test_account_validation_redacts_inputs_under_mount_prefix(sessions, password, caplog):
    parent = FastAPI()
    parent.mount("/api", app)
    with TestClient(parent) as mounted:
        for path in ("/api/auth/login", "/api/users"):
            result = mounted.post(path, json={"email": "invalid", "password": password * 7},
                                  headers=headers(sessions, "ADMIN"))
            assert result.status_code == 422
            assert password not in result.text and password not in caplog.text


def test_token_expiration_signature_and_claim_checks(client, sessions):
    valid = headers(sessions, "ADMIN")["Authorization"].split()[1]
    claims = jwt.decode(valid, auth.SIGNING_KEY, algorithms=["HS256"], audience="reconciliation-api")
    expired = datetime.now(timezone.utc) - timedelta(minutes=1)
    for token in (
        "malformed",
        jwt.encode({**claims, "exp": expired}, auth.SIGNING_KEY, algorithm="HS256"),
        jwt.encode({k: v for k, v in claims.items() if k != "exp"}, auth.SIGNING_KEY, algorithm="HS256"),
        jwt.encode(claims, secrets.token_urlsafe(48), algorithm="HS256"),
        jwt.encode({**claims, "aud": "other"}, auth.SIGNING_KEY, algorithm="HS256"),
    ):
        response = client.get("/transactions", headers={"Authorization": "Bearer " + token})
        assert response.status_code == 401
        assert token not in response.text


def test_user_creation_activation_and_revocation(client, sessions, password):
    admin = headers(sessions, "ADMIN")
    payload = {"email": "New@example.org", "role": "VIEWER", "password": password}
    created = client.post("/users", json=payload, headers=admin)
    assert created.status_code == 201
    assert created.json()["email"] == "new@example.org"
    assert "password" not in created.text
    uid = created.json()["id"]
    with sessions() as db:
        stored = db.get(User, uid).password_hash
        assert stored.startswith("$argon2id$") and auth.hasher.verify(stored, password)
    assert client.post("/users", json={**payload, "email": "new@example.org"}, headers=admin).status_code == 409
    short = password[:10]
    invalid = client.post("/users", json={**payload, "password": short}, headers=admin)
    assert invalid.status_code == 422 and short not in invalid.text
    token = login(client, payload["email"], password).json()["access_token"]
    old = {"Authorization": "Bearer " + token}
    path = f"/users/{uid}/active"
    assert client.patch(path, json={"is_active": False}, headers=admin).status_code == 200
    assert login(client, payload["email"], password).status_code == 401
    assert client.get("/auth/me", headers=old).status_code == 401
    assert client.patch(path, json={"is_active": True}, headers=admin).status_code == 200
    assert client.get("/auth/me", headers=old).status_code == 401
    assert login(client, payload["email"], password).status_code == 200
    assert client.patch("/users/1/active", json={"is_active": False}, headers=admin).status_code == 400
    assert client.patch("/users/999/active", json={"is_active": False}, headers=admin).status_code == 404


def test_business_routes_reject_unauthenticated_requests(client):
    assert client.get("/health").status_code == 200
    for path, operations in app.openapi()["paths"].items():
        if path in ("/", "/health", "/auth/login"):
            continue
        for method in operations:
            response = client.request(method, path.format(run_id=1, user_id=1))
            assert response.status_code == 401, (method, path)


@pytest.mark.parametrize("role", ["VIEWER", "ANALYST", "ADMIN"])
def test_role_matrix(client, sessions, role):
    credentials = headers(sessions, role)
    for path in ("/transactions", "/import-batches", "/reconciliation-results", "/reconciliation-runs",
                 "/analytics/summary", "/analytics/trends", "/analytics/transactions"):
        assert client.get(path, headers=credentials).status_code == 200
    for path in ("/analytics/runs/1", "/reconciliation-runs/1", "/reconciliation-runs/1/results",
                 "/reconciliation-runs/1/export"):
        assert client.get(path, headers=credentials).status_code == 404
    for path in ("/transactions", "/transactions/import-csv", "/reconcile",
                 "/reconcile/batches", "/reconciliation-runs"):
        response = client.post(path, headers=credentials)
        assert response.status_code == (403 if role == "VIEWER" else 422)
    if role != "ADMIN":
        assert client.post("/users", headers=credentials).status_code == 403
        assert client.patch("/users/1/active", headers=credentials, json={"is_active": False}).status_code == 403


def test_role_is_rechecked_for_existing_tokens(client, sessions):
    credentials = headers(sessions, "ADMIN")
    with sessions.begin() as db:
        db.get(User, 1).role = "VIEWER"
    assert client.post("/users", headers=credentials).status_code == 403


def test_admin_import_analyst_run_viewer_report(client, sessions):
    admin = headers(sessions, "ADMIN")
    ids = []
    for source in ("A", "B"):
        content = (
            "transaction_reference,source,amount,currency,status,transaction_date\n"
            f"DEMO,{source},15.00,INR,SUCCESS,2026-01-01\n"
        )
        response = client.post("/transactions/import-csv", headers=admin,
                               files={"file": ("demo.csv", content, "text/csv")})
        assert response.status_code == 200
        ids.append(response.json()["batch_id"])
    payload = {"source_a_batch_id": ids[0], "source_b_batch_id": ids[1]}
    response = client.post("/reconciliation-runs", json=payload, headers=headers(sessions, "ANALYST"))
    assert response.status_code == 201
    run_id = response.json()["id"]
    viewer = headers(sessions, "VIEWER")
    assert client.post("/reconciliation-runs", json=payload, headers=viewer).status_code == 403
    assert client.get(f"/analytics/runs/{run_id}", headers=viewer).json()["matched_count"] == 1
    report = client.get(f"/reconciliation-runs/{run_id}/export", headers=viewer)
    assert report.status_code == 200 and "MATCHED" in report.text


def test_cors_explicit_origins_only(client):
    for origin, expected in [("https://frontend.example.org", 200), ("https://other.example.org", 400)]:
        response = client.options("/transactions", headers={
            "Origin": origin, "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization",
        })
        assert response.status_code == expected
        assert response.headers.get("access-control-allow-origin") == (origin if expected == 200 else None)


def test_config_rejects_missing_secret_invalid_expiry_and_wildcards(monkeypatch):
    with monkeypatch.context() as env:
        env.delenv("JWT_SECRET_KEY")
        with pytest.raises(RuntimeError):
            auth.read_config()
    for name, value in [("JWT_SECRET_KEY", "short"), ("JWT_EXPIRE_MINUTES", "0"), ("CORS_ORIGINS", "*")]:
        with monkeypatch.context() as env:
            env.setenv(name, value)
            with pytest.raises(RuntimeError):
                auth.read_config()


def test_bootstrap_is_initial_only(sessions, password):
    with sessions.begin() as db:
        db.delete(db.get(User, 1))
    payload = auth.CreateUser(email="first@example.org", password=password, role="ADMIN")
    with sessions() as db:
        bootstrap(db, payload)
    with sessions() as db, pytest.raises(SystemExit, match="already exists"):
        bootstrap(db, payload)
    with sessions() as db:
        assert db.query(User).filter_by(role="ADMIN").count() == 1


def test_account_throttle_expires_and_does_not_expose_credentials(client, password, redis_client, caplog):
    wrong = secrets.token_urlsafe(24)
    for _ in range(5):
        assert login(client, "ADMIN@example.org", wrong).status_code == 401
    blocked = login(client, "admin@example.org", password)
    assert blocked.status_code == 429
    assert 0 < int(blocked.headers["retry-after"]) <= 300
    assert login(client, "viewer@example.org", password).status_code == 200
    assert wrong not in caplog.text and password not in caplog.text
    for key in redis_client.keys("*:account:*"):
        redis_client.expire(key, 0)
    assert login(client, "admin@example.org", password).status_code == 200


def test_peer_limit_applies_across_accounts_and_ignores_spoofed_header(client, password):
    for n in range(30):
        auth.login_throttle.reserve(f"local{n}@example.org", "testclient")
    result = client.post("/auth/login", json={"email": "admin@example.org", "password": password},
                         headers={"X-Forwarded-For": "192.0.2.1"})
    assert result.status_code == 429


def test_parallel_attempt_reservations_are_bounded():
    server = fakeredis.FakeServer()
    workers = [auth.LoginThrottle(fakeredis.FakeRedis(server=server)) for _ in range(3)]

    def attempt(n):
        try:
            workers[n % 3].reserve("example@example.org", str(n))
            return True
        except auth.HTTPException as exc:
            assert exc.status_code == 429
            return False

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(attempt, range(20))) == 5


def test_shared_peer_limit_and_late_release_do_not_erase_new_attempts():
    server = fakeredis.FakeServer()
    first = auth.LoginThrottle(fakeredis.FakeRedis(server=server))
    second = auth.LoginThrottle(fakeredis.FakeRedis(server=server))
    reservation = first.reserve("old@example.org", "peer")
    for key in reservation[0]:
        first.connection.expire(key, 0)
    for n in range(30):
        second.reserve(f"account{n}@example.org", "peer")
    first.release(reservation)
    with pytest.raises(auth.HTTPException) as blocked:
        first.reserve("other@example.org", "peer")
    assert blocked.value.status_code == 429
    assert all(b"@example.org" not in key for key in second.connection.keys())


def test_redis_outage_denies_login_without_exposing_connection_details(client, password, redis_client,
                                                                      monkeypatch, caplog):
    def unavailable(*args, **kwargs):
        raise RedisConnectionError("private-test-configuration")

    monkeypatch.setattr(redis_client, "eval", unavailable)
    response = login(client, "admin@example.org", password)
    assert response.status_code == 503 and response.headers["retry-after"] == "5"
    assert "private-test-configuration" not in caplog.text + response.text
    assert "access_token" not in response.text


def test_unauthenticated_request_never_reads_cached_analytics(client, sessions, redis_client, monkeypatch):
    assert client.get("/analytics/summary", headers=headers(sessions, "VIEWER")).status_code == 200
    monkeypatch.setattr(redis_client, "get", lambda *args: pytest.fail("cache read before authorization"))
    assert client.get("/analytics/summary").status_code == 401
    token = headers(sessions, "VIEWER")
    with sessions.begin() as db:
        db.get(User, 3).is_active = False
    assert client.get("/analytics/summary", headers=token).status_code == 401


def test_signed_tokens_reject_invalid_claim_types_and_lifetimes(client, sessions):
    token = headers(sessions, "ADMIN")["Authorization"].split()[1]
    claims = jwt.decode(token, auth.SIGNING_KEY, algorithms=["HS256"], audience="reconciliation-api")
    for change in ({"ver": True}, {"sub": "01"}, {"sub": "9" * 40},
                   {"exp": str(claims["exp"])}, {"exp": claims["exp"] + 600},
                   {"aud": ["reconciliation-api", "another-service"]}):
        signed = jwt.encode({**claims, **change}, auth.SIGNING_KEY, algorithm="HS256")
        result = client.get("/auth/me", headers={"Authorization": "Bearer " + signed})
        assert result.status_code == 401
        assert signed not in result.text


def test_stale_admin_cannot_disable_last_admin_or_create_users(client, sessions, password):
    original = headers(sessions, "ADMIN")
    body = {"email": "second@example.org", "role": "ADMIN", "password": password}
    second_id = client.post("/users", json=body, headers=original).json()["id"]
    with sessions() as db:
        token = auth.issue_token(db.get(User, second_id))
        # Pause the second request just after its dependency authenticated the actor.
        stale = auth.current_user(auth.HTTPAuthorizationCredentials(scheme="Bearer", credentials=token), db)
    assert client.patch(f"/users/{second_id}/active", json={"is_active": False}, headers=original).status_code == 200
    with sessions() as db, pytest.raises(auth.HTTPException) as denied:
        auth.set_active(1, auth.Activation(is_active=False), stale, db)
    assert denied.value.status_code == 401
    with sessions() as db, pytest.raises(auth.HTTPException) as denied:
        auth.create_user(auth.CreateUser(**{**body, "email": "third@example.org"}), stale, db)
    assert denied.value.status_code == 401
    with sessions() as db:
        assert db.query(User).filter_by(role="ADMIN", is_active=True).one().id == 1


def test_concurrent_bootstrap_creates_one_admin(tmp_path, password):
    engine = create_engine("sqlite:///" + (tmp_path / "bootstrap.db").as_posix())
    User.__table__.create(engine)
    factory = sessionmaker(engine)
    barrier = Barrier(2)

    def initialize(index):
        payload = auth.CreateUser(email=f"initial{index}@example.org", password=password, role="ADMIN")
        with factory() as db:
            barrier.wait(timeout=10)
            try:
                bootstrap(db, payload)
                return True
            except SystemExit as exc:
                assert "already exists" in str(exc)
                return False

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sum(pool.map(initialize, [1, 2])) == 1
        with factory() as db:
            assert db.query(User).one().role == "ADMIN"
    finally:
        engine.dispose()


@pytest.mark.parametrize("origin", ["https://localhost:bad", "http://a:65536", "https://a b"])
def test_invalid_cors_configuration_fails_closed(monkeypatch, origin):
    monkeypatch.setenv("CORS_ORIGINS", origin)
    with pytest.raises(RuntimeError):
        auth.read_config()



def test_session_rotation_csrf_and_logout(client, password, sessions):
    from backend.models import RefreshSession
    response = login(client, "admin@example.org", password)
    raw = client.cookies.get("ledgerly_local")
    assert raw and "httponly" in response.headers["set-cookie"].lower()
    assert "samesite=strict" in response.headers["set-cookie"].lower()
    with sessions() as db:
        row = db.scalar(select(RefreshSession))
        assert row.token_hash == auth.hashlib.sha256(raw.encode()).hexdigest()
        assert raw not in str(vars(row))
    assert client.post("/auth/refresh").status_code == 403
    csrf = {"X-Ledgerly": "1"}
    for path in ("/auth/refresh", "/auth/logout"):
        assert client.post(path, headers={**csrf, "Origin": "https://other.example.org"}).status_code == 403
    refreshed = client.post("/auth/refresh", headers=csrf)
    assert refreshed.status_code == 200
    assert raw != client.cookies.get("ledgerly_local")
    bearer = {"Authorization": "Bearer " + refreshed.json()["access_token"]}
    assert client.get("/auth/me", headers=bearer).status_code == 200
    assert client.post("/auth/logout", headers=csrf).status_code == 204
    assert not client.cookies.get("ledgerly_local")
    assert client.get("/auth/me", headers=bearer).status_code == 401
    assert client.post("/auth/refresh", headers=csrf).status_code == 401


def test_expired_cookie_and_replayed_generation(client, password, sessions):
    from backend.models import RefreshSession
    csrf = {"X-Ledgerly": "1"}
    login(client, "viewer@example.org", password)
    original = client.cookies.get("ledgerly_local")
    assert client.post("/auth/refresh", headers=csrf).status_code == 200
    with sessions.begin() as db:
        db.get(RefreshSession, original.split(".")[0]).rotated_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    with TestClient(app) as replay:
        replay.cookies.set("ledgerly_local", original)
        assert replay.post("/auth/refresh", headers=csrf).status_code == 401
    assert client.post("/auth/refresh", headers=csrf).status_code == 401
    login(client, "viewer@example.org", password)
    with sessions.begin() as db:
        sid = client.cookies.get("ledgerly_local").split(".")[0]
        db.get(RefreshSession, sid).expires_at = datetime.now(timezone.utc) - timedelta(seconds=5)
    assert client.post("/auth/refresh", headers=csrf).status_code == 401


def test_https_cookie_and_login_origin(sessions, password):
    with TestClient(app, base_url="https://finance.example.org") as browser:
        data = {"email": "admin@example.org", "password": password}
        headers = {"X-Ledgerly": "1", "Origin": "https://evil.example.org"}
        assert browser.post("/auth/login", json=data, headers=headers).status_code == 403
        headers["Origin"] = "https://finance.example.org"
        cookie = browser.post("/auth/login", json=data, headers=headers).headers["set-cookie"]
        assert "__Host-ledgerly=" in cookie and "Secure" in cookie and "HttpOnly" in cookie
        assert browser.post("/auth/refresh", headers=headers).status_code == 200


def test_directory_paging_permissions_and_activation(client, sessions, password):
    admin = headers(sessions, "ADMIN")
    for role in ("VIEWER", "ANALYST"):
        assert client.get("/users", headers=headers(sessions, role)).status_code == 403
    page = client.get("/users?limit=1&skip=1", headers=admin).json()
    assert page["total"] == 3 and page["items"][0]["id"] == 2
    assert set(page["items"][0]) == {"id", "email", "role", "is_active", "created_at"}
    assert client.get("/users?q=%25", headers=admin).json()["total"] == 0
    assert client.get("/users?q=VIEW&role=VIEWER", headers=admin).json()["total"] == 1
    login(client, "viewer@example.org", password)
    assert client.patch("/users/3/active", headers=admin, json={"is_active": False}).status_code == 200
    assert client.get("/users?active=false&q=3", headers=admin).json()["total"] == 1
    assert client.post("/auth/refresh", headers={"X-Ledgerly": "1"}).status_code == 401
    assert client.get("/users?limit=101", headers=admin).status_code == 422


def test_safe_field_guidance(client, sessions):
    result = client.post("/users", headers=headers(sessions, "ADMIN"),
                         json={"email": "private-invalid", "password": "private", "role": "ROOT"})
    assert result.status_code == 422
    assert "private" not in result.text and "ROOT" not in result.text
    assert {v["field"] for v in result.json()["issues"]} == {"email", "password", "role"}
    assert "15" in result.json()["detail"]
