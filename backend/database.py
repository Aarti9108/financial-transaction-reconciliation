import os

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.orm import sessionmaker

if not os.getenv("PYTHON_DOTENV_DISABLED"):
    load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")

if not DATABASE_URL:
    raise ValueError("DATABASE_URL is missing. Check your .env file.")


def build_engine(value, *, production=False):
    try:
        url = make_url(value)
    except (ArgumentError, ValueError):
        raise RuntimeError("Invalid database connection URL.") from None
    if url.drivername in {"postgres", "postgresql"}:
        url = url.set(drivername="postgresql+psycopg")
    if production and (
        url.drivername != "postgresql+psycopg"
        or url.query.get("sslmode") not in ("require", "verify-full")
    ):
        raise RuntimeError("Production requires a TLS PostgreSQL connection.")
    options = {}
    if url.drivername == "postgresql+psycopg":
        options = dict(
            pool_size=3, max_overflow=1, pool_timeout=10,
            pool_pre_ping=True, pool_recycle=300,
            connect_args={"connect_timeout": 10, "prepare_threshold": None},
        )
    return create_engine(url, hide_parameters=True, **options)


engine = build_engine(DATABASE_URL, production=os.getenv("RENDER") == "true")

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine
)


def get_db():
    with SessionLocal() as db:
        yield db


def test_connection():
    with engine.connect() as connection:
        result = connection.execute(text("SELECT 1"))
        print("Database connected successfully:", result.scalar())
        
def create_tables():
    from backend.models import Base

    Base.metadata.create_all(bind=engine)
    print("Database tables created successfully!")
