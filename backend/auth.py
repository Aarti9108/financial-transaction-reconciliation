"""Authentication and user administration. Only public user fields leave this module."""
import logging
import os
import secrets
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from math import ceil
from threading import Lock
from time import monotonic
from typing import Literal
from urllib.parse import urlsplit

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, EmailStr, Field, PrivateAttr, SecretStr, StrictBool, field_validator
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import User

logger = logging.getLogger(__name__)
router = APIRouter()
bearer = HTTPBearer(auto_error=False)
hasher = PasswordHasher()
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
    return key, int(minutes) * 60, origins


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
    created_at: datetime


class Activation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    is_active: StrictBool


class AccessToken(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int


def issue_token(user: User):
    now = datetime.now(timezone.utc)
    return jwt.encode({
        "sub": str(user.id), "ver": user.token_version, "iat": now,
        "exp": now + timedelta(seconds=TOKEN_SECONDS),
        "iss": "financial-reconciliation", "aud": "reconciliation-api",
    }, SIGNING_KEY, algorithm="HS256")


def unauthorized():
    return HTTPException(401, "Authentication failed.", headers={"WWW-Authenticate": "Bearer"})


class LoginThrottle:
    """Bound failed and concurrent attempts per account and peer in this process."""

    WINDOW = 300
    MAX_KEYS = 10000

    def __init__(self):
        self.lock = Lock()
        self.buckets = OrderedDict()

    def reserve(self, email, peer):
        limits = [(("account", email), 5), (("peer", peer), 30)]
        with self.lock:
            now = monotonic()
            # Fixed expiry windows are ordered by first attempt, not last access.
            while self.buckets and next(iter(self.buckets.values()))[0] <= now:
                self.buckets.popitem(last=False)
            for key, limit in limits:
                if key in self.buckets:
                    expiry, count = self.buckets[key]
                    if count >= limit:
                        raise HTTPException(429, "Too many login attempts.",
                                            headers={"Retry-After": str(ceil(expiry - now))})
            if len(self.buckets) + sum(key not in self.buckets for key, _ in limits) > self.MAX_KEYS:
                raise HTTPException(429, "Too many login attempts.", headers={"Retry-After": "30"})
            reservations = []
            for key, _ in limits:
                expiry, count = self.buckets.get(key, (now + self.WINDOW, 0))
                self.buckets[key] = (expiry, count + 1)
                reservations.append((key, expiry))
            return reservations

    def release(self, reservations):
        with self.lock:
            for key, expiry in reservations:
                if key in self.buckets and self.buckets[key][0] == expiry:
                    count = self.buckets[key][1]
                    if count == 1:
                        del self.buckets[key]
                    else:
                        self.buckets[key] = (expiry, count - 1)


login_throttle = LoginThrottle()


@router.post("/auth/login", response_model=AccessToken)
def login(payload: Login, request: Request, response: Response, db: Session = Depends(get_db)):
    peer = request.client.host if request.client else "unknown"
    reservations = login_throttle.reserve(payload.email, peer)
    user = db.scalar(select(User).where(User.email == payload.email))
    try:
        verified = hasher.verify(user.password_hash if user else DUMMY_HASH,
                                 payload.password.get_secret_value())
    except (InvalidHashError, VerificationError):
        verified = False
    if not verified or not user or not user.is_active:
        logger.warning("Login rejected")
        raise unauthorized()
    login_throttle.release(reservations)
    response.headers["Cache-Control"] = "no-store"
    return AccessToken(access_token=issue_token(user), expires_in=TOKEN_SECONDS)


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
        result = PublicUser.model_validate(user)
    logger.info("User activation request completed")
    return result
