"""Authentication and user administration. Only public user fields leave this module."""
import hashlib
import hmac
import logging
import os
import secrets
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
from threading import BoundedSemaphore
from typing import Literal
from urllib.parse import urlsplit

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import APIRouter, Depends, Query, HTTPException, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, EmailStr, Field, PrivateAttr, SecretStr, StrictBool, field_validator
from sqlalchemy import select, text, update, or_, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import User, RefreshSession
from backend.schemas import UtcTimestamp
from backend.reconciliation import as_utc
from backend.redis_store import LoginThrottle

logger = logging.getLogger(__name__)
router = APIRouter()
bearer = HTTPBearer(auto_error=False)
hasher = PasswordHasher()
# Bound simultaneous Argon2 allocations on the single 512 MB service.
password_slots = BoundedSemaphore(2) if os.getenv("RENDER") == "true" else nullcontext()
Role = Literal["ADMIN", "ANALYST", "VIEWER"]


def read_config():
    key = os.getenv("JWT_SECRET_KEY", "").strip()
    if len(key.encode()) < 32 or len(set(key)) < 8:
        raise RuntimeError("Set JWT_SECRET_KEY to a randomly generated secret of at least 32 bytes.")
    minutes = os.getenv("JWT_EXPIRE_MINUTES", "30")
    if not minutes.isascii() or not minutes.isdigit() or len(minutes) > 4 or not 1 <= int(minutes) <= 1440:
        raise RuntimeError("JWT_EXPIRE_MINUTES must be between 1 and 1440.")
    origins = [s.strip() for s in os.getenv("CORS_ORIGINS", "").split(",") if s.strip()]
    for origin in origins:
        try:
            parsed = urlsplit(origin)
            port = parsed.port
        except ValueError:
            raise RuntimeError("Invalid CORS origin.") from None
        if (parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username is not None
                or port == 0 or origin.endswith(":") or any(c.isspace() for c in origin)
                or "*" in origin or origin != f"{parsed.scheme}://{parsed.netloc}"):
            raise RuntimeError("CORS_ORIGINS requires explicit HTTP or HTTPS origins.")
    return key, min(int(minutes), 30) * 60, origins


SIGNING_KEY, TOKEN_SECONDS, CORS_ORIGINS = read_config()
DUMMY_HASH = hasher.hash(secrets.token_urlsafe(32))


class Login(BaseModel):
    email: EmailStr
    password: SecretStr = Field(min_length=1, max_length=256)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, email):
        return email.lower()


class CreateUser(Login):
    model_config = ConfigDict(extra="forbid")
    role: Role
    password: SecretStr = Field(min_length=15, max_length=256)

    @field_validator("password")
    @classmethod
    def reject_blank(cls, password):
        if not password.get_secret_value().strip():
            raise ValueError("Password cannot be blank.")
        return password


class PublicUser(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    _version: int = PrivateAttr()
    id: int
    email: EmailStr
    role: Role
    is_active: bool
    created_at: UtcTimestamp


class Activation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    is_active: StrictBool


class AccessToken(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int


def issue_token(user: User, session_id: str | None = None):
    now = datetime.now(timezone.utc)
    return jwt.encode({
        **({"sid": session_id} if session_id else {}),
        "sub": str(user.id), "ver": user.token_version, "iat": now,
        "exp": now + timedelta(seconds=TOKEN_SECONDS),
        "iss": "financial-reconciliation", "aud": "reconciliation-api",
    }, SIGNING_KEY, algorithm="HS256")


def unauthorized():
    return HTTPException(401, "Authentication failed.", headers={"WWW-Authenticate": "Bearer"})


login_throttle = LoginThrottle()


@router.post("/auth/login", response_model=AccessToken)
def login(payload: Login, request: Request, response: Response, db: Session = Depends(get_db)):
    # Browser login changes the cookie too. Keep non-browser JSON clients compatible.
    if request.headers.get("origin") or request.headers.get("sec-fetch-site"):
        check_browser(request)
    peer = request.client.host if request.client else "unknown"
    reservations = login_throttle.reserve(payload.email, peer)
    user = db.scalar(select(User).where(User.email == payload.email))
    try:
        with password_slots:
            verified = hasher.verify(user.password_hash if user else DUMMY_HASH,
                                     payload.password.get_secret_value())
    except (InvalidHashError, VerificationError):
        verified = False
    if not verified or not user or not user.is_active:
        logger.warning("Login rejected")
        raise unauthorized()
    login_throttle.release(reservations)
    now = datetime.now(timezone.utc)
    session = RefreshSession(id=secrets.token_hex(16), user_id=user.id,
                             token_version=user.token_version, generation=0,
                             expires_at=now + timedelta(days=7))
    db.add(session)
    return rotate(session, user, db, response, request, now)


def current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> PublicUser:
    if not credentials:
        raise unauthorized()
    try:
        claims = jwt.decode(
            credentials.credentials, SIGNING_KEY, algorithms=["HS256"],
            issuer="financial-reconciliation", audience="reconciliation-api",
            options={"require": ["sub", "iat", "exp", "ver", "iss", "aud"], "strict_aud": True},
        )
        user_id = int(claims["sub"])
        if (not 0 < user_id <= 2147483647 or str(user_id) != claims["sub"]
                or any(type(claims[k]) is not int for k in ("iat", "exp", "ver"))
                or not 0 < claims["exp"] - claims["iat"] <= TOKEN_SECONDS):
            raise unauthorized()
    except (jwt.InvalidTokenError, TypeError, ValueError, OverflowError):
        raise unauthorized() from None
    user = db.get(User, user_id)
    if not user or not user.is_active or user.token_version != claims["ver"]:
        raise unauthorized()
    if "sid" in claims:
        if not isinstance(claims["sid"], str) or len(claims["sid"]) != 32:
            raise unauthorized()
        session = db.get(RefreshSession, claims["sid"])
        if (not session or session.user_id != user_id or session.revoked
                or session.token_version != user.token_version
                or as_utc(session.expires_at) <= datetime.now(timezone.utc)):
            raise unauthorized()
    identity = PublicUser.model_validate(user)
    identity._version = user.token_version
    # Release the auth lookup before business endpoints start their own transactions.
    db.rollback()
    return identity


@router.get("/auth/me", response_model=PublicUser)
def me(user: PublicUser = Depends(current_user)):
    return user


def business_access(request: Request, user: PublicUser = Depends(current_user)):
    if request.method not in ("GET", "HEAD") and user.role not in ("ADMIN", "ANALYST"):
        logger.warning("Business write denied")
        raise HTTPException(403, "Insufficient permissions.")


def admin(user: PublicUser = Depends(current_user)):
    if user.role != "ADMIN":
        logger.warning("User administration denied")
        raise HTTPException(403, "Insufficient permissions.")
    return user


def new_user(payload: CreateUser):
    with password_slots:
        return User(email=payload.email, role=payload.role,
                    password_hash=hasher.hash(payload.password.get_secret_value()))


def lock_user_writes(db: Session):
    # Serialize the check and write, including CLI bootstrap, across processes.
    dialect = db.get_bind().dialect.name
    if dialect == "postgresql":
        db.execute(text("LOCK TABLE users IN SHARE ROW EXCLUSIVE MODE"))
    elif dialect == "sqlite":
        db.execute(text("BEGIN IMMEDIATE"))


def authorize_write(db: Session, actor: PublicUser):
    lock_user_writes(db)
    # The actor may have been disabled while this request waited for the lock.
    current = db.get(User, actor.id, populate_existing=True)
    if not current or not current.is_active or current.token_version != actor._version:
        raise unauthorized()
    if current.role != "ADMIN":
        raise HTTPException(403, "Insufficient permissions.")


@router.post("/users", response_model=PublicUser, status_code=201)
def create_user(payload: CreateUser, actor: PublicUser = Depends(admin), db: Session = Depends(get_db)):
    user = new_user(payload)
    try:
        with db.begin():
            authorize_write(db, actor)
            db.add(user)
            db.flush()
            result = PublicUser.model_validate(user)
    except IntegrityError:
        if db.scalar(select(User.id).where(User.email == payload.email)) is not None:
            raise HTTPException(409, "Email already registered.") from None
        raise
    logger.info("User created")
    return result


@router.patch("/users/{user_id}/active", response_model=PublicUser)
def set_active(user_id: int, payload: Activation, actor: PublicUser = Depends(admin),
               db: Session = Depends(get_db)):
    if actor.id == user_id and not payload.is_active:
        raise HTTPException(400, "You cannot deactivate your own account.")
    with db.begin():
        # A distinct active administrator must still exist when the target is disabled.
        authorize_write(db, actor)
        user = db.get(User, user_id, with_for_update=True)
        if user is None:
            raise HTTPException(404, "User not found.")
        if user.is_active != payload.is_active:
            user.is_active = payload.is_active
            user.token_version += 1
            db.execute(update(RefreshSession).where(RefreshSession.user_id == user_id).values(revoked=True))
        result = PublicUser.model_validate(user)
    logger.info("User activation request completed")
    return result



def check_browser(request: Request):
    # A non-simple header requires CORS preflight. Only configured origins
    # may make credentialed cross-origin requests.
    origin = request.headers.get("origin")
    allowed = [*CORS_ORIGINS, str(request.base_url).rstrip("/")]
    if os.getenv("RENDER") == "true":
        allowed = ["https://" + os.environ["RENDER_EXTERNAL_HOSTNAME"]]
    if request.headers.get("x-ledgerly") != "1" or (origin and origin not in allowed):
        raise HTTPException(403, "Untrusted browser request.")


def cookie_name(request):
    local = request.url.hostname in {"localhost", "127.0.0.1", "::1", "testserver"}
    secure = request.url.scheme == "https" or not local or os.getenv("COOKIE_SECURE") == "1"
    return ("__Host-ledgerly" if secure else "ledgerly_local"), secure


def signature(payload):
    return hmac.digest(SIGNING_KEY.encode(), ("refresh:" + payload).encode(), "sha256").hex()


def rotate(session, user, db, response, request, now):
    session.generation += 1
    session.rotated_at = now
    payload = f"{session.id}.{session.generation}.{secrets.token_hex(32)}"
    raw = payload + "." + signature(payload)
    session.token_hash = hashlib.sha256(raw.encode()).hexdigest()
    remaining = max(1, int((as_utc(session.expires_at) - now).total_seconds()))
    token = issue_token(user, session.id)
    db.commit()
    name, secure = cookie_name(request)
    response.set_cookie(name, raw, max_age=remaining, secure=secure, httponly=True,
                        samesite="strict", path="/")
    response.headers["Cache-Control"] = "no-store"
    return AccessToken(access_token=token, expires_in=TOKEN_SECONDS)


def locked_session(request, db):
    raw = request.cookies.get(cookie_name(request)[0])
    if not raw:
        raise unauthorized()
    check_browser(request)
    try:
        sid, generation, nonce, mac = raw.split(".")
        if not secrets.compare_digest(mac, signature(f"{sid}.{generation}.{nonce}")):
            raise unauthorized()
        generation = int(generation)
    except (ValueError, TypeError):
        raise unauthorized() from None
    if db.get_bind().dialect.name == "sqlite":
        db.execute(text("BEGIN IMMEDIATE"))
    session = db.get(RefreshSession, sid, with_for_update=True)
    if not session:
        raise unauthorized()
    return session, generation, hashlib.sha256(raw.encode()).hexdigest()


@router.post("/auth/refresh", response_model=AccessToken)
def refresh(request: Request, response: Response, db: Session = Depends(get_db)):
    session, generation, digest = locked_session(request, db)
    now = datetime.now(timezone.utc)
    if session.revoked or as_utc(session.expires_at) <= now:
        raise unauthorized()
    if not secrets.compare_digest(digest, session.token_hash):
        # Never issue credentials for a used cookie. A racing tab can retry
        # using the winner's cookie without invalidating the new session.
        if (generation == session.generation - 1
                and now - as_utc(session.rotated_at) < timedelta(seconds=5)):
            raise HTTPException(409, "Session already renewed. Retry with the current cookie.")
        session.revoked = True
        db.commit()
        raise unauthorized()
    user = db.get(User, session.user_id)
    if not user or not user.is_active or session.token_version != user.token_version:
        raise unauthorized()
    return rotate(session, user, db, response, request, now)


@router.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    session, _, _ = locked_session(request, db)
    session.revoked = True
    db.commit()
    name, secure = cookie_name(request)
    response.delete_cookie(name, path="/", secure=secure, httponly=True, samesite="strict")
    response.headers["Cache-Control"] = "no-store"


class Directory(BaseModel):
    items: list[PublicUser]
    total: int


@router.get("/users", response_model=Directory)
def directory(q: str = Query("", max_length=254), role: Role | None = None,
              active: bool | None = None, skip: int = Query(0, ge=0),
              limit: int = Query(20, ge=1, le=100),
              actor: PublicUser = Depends(admin), db: Session = Depends(get_db)):
    clauses = []
    term = q.strip()
    if term:
        email = User.email.icontains(term, autoescape=True)
        if term.isascii() and term.isdecimal() and int(term) <= 2147483647:
            clauses.append(or_(email, User.id == int(term)))
        else:
            clauses.append(email)
    if role:
        clauses.append(User.role == role)
    if active is not None:
        clauses.append(User.is_active == active)
    total = db.scalar(select(func.count()).select_from(User).where(*clauses))
    users = db.scalars(select(User).where(*clauses).order_by(User.id.desc()).offset(skip).limit(limit))
    return Directory(items=list(users), total=total)
