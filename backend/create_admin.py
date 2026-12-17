"""Run once with python -m backend.create_admin from an interactive terminal."""
import getpass
import sys
import warnings

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from backend.auth import CreateUser, lock_user_writes, new_user
from backend.database import SessionLocal
from backend.models import User


def bootstrap(db, payload: CreateUser):
    if payload.role != "ADMIN":
        raise ValueError("Only an initial administrator can be created.")
    user = new_user(payload)
    with db.begin():
        lock_user_writes(db)
        if db.scalar(select(User.id).where(User.role == "ADMIN").limit(1)) is not None:
            raise SystemExit("An administrator already exists.")
        db.add(user)


def main():
    if not sys.stdin.isatty():
        raise SystemExit("An interactive terminal is required.")
    try:
        email = input("Administrator email: ")
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            password = getpass.getpass("Password (15–256 characters): ")
            if password != getpass.getpass("Confirm password: "):
                raise SystemExit("Passwords do not match.")
        payload = CreateUser(email=email, password=password, role="ADMIN")
        with SessionLocal() as db:
            bootstrap(db, payload)
    except (ValidationError, getpass.GetPassWarning, EOFError):
        raise SystemExit("Invalid administrator details or unavailable secure input.") from None
    except SQLAlchemyError:
        raise SystemExit("Administrator creation failed. Check the database and migrations.") from None
    print("Initial administrator created.")


if __name__ == "__main__":
    main()
