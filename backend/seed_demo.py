"""One-time interactive viewer and sample setup, before the first admin."""
import csv
import getpass
import hashlib
import io
import os
import sys
import warnings
from pathlib import Path

from pydantic import ValidationError
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError

from backend.auth import CreateUser, new_user
from backend.database import SessionLocal, engine
from backend.models import (
    ImportBatch, ReconciliationResult, ReconciliationRun, RefreshSession, Transaction, User,
)
from backend.reconciliation import reconcile_transactions
from backend.schemas import TransactionCreate

SAMPLES = Path(__file__).resolve().parents[1] / "sample-data"


def seed(db, viewer: CreateUser):
    if viewer.role != "VIEWER":
        raise ValueError("Only a viewer can be seeded.")
    with db.begin():
        if db.get_bind().dialect.name == "postgresql":
            db.execute(text("LOCK TABLE users, refresh_sessions, import_batches, transactions, "
                            "reconciliation_runs, reconciliation_results IN SHARE ROW EXCLUSIVE MODE NOWAIT"))
        for table in (User, RefreshSession, ImportBatch, Transaction, ReconciliationRun, ReconciliationResult):
            if db.scalar(select(table.id).limit(1)) is not None:
                raise ValueError("Database is not empty.")
        db.add(new_user(viewer))
        batches, sources = [], []
        for filename in ("bank.csv", "gateway.csv"):
            data = (SAMPLES / filename).read_bytes()
            rows = [TransactionCreate.model_validate(r) for r in
                    csv.DictReader(io.StringIO(data.decode("utf-8-sig")), strict=True)]
            batch = ImportBatch(filename=filename, file_hash=hashlib.sha256(data).hexdigest(),
                                transaction_count=len(rows))
            db.add(batch)
            db.flush()
            batches.append(batch.id)
            source = []
            for row in rows:
                txn = Transaction(batch_id=batch.id, **row.model_dump())
                db.add(txn)
                db.flush()
                source.append(dict(row.model_dump(), transaction_id=txn.id))
            sources.append(source)
        results = reconcile_transactions(*sources, include_details=True)
        matched = sum(r["status"] == "MATCHED" for r in results)
        if (len(results), matched) != (12, 5):
            raise ValueError("Unexpected sample outcomes.")
        run = ReconciliationRun(source_a_batch_id=batches[0], source_b_batch_id=batches[1],
                                total_references=len(results), matched_count=matched,
                                discrepancy_count=len(results) - matched)
        db.add(run)
        db.flush()
        db.add_all(ReconciliationResult(run_id=run.id, **row) for row in results)


def main():
    if not sys.stdin.isatty() or os.getenv("PYTHON_DOTENV_DISABLED") != "1":
        raise SystemExit("Use an interactive terminal with dotenv disabled.")
    url = engine.url
    if (url.drivername != "postgresql+psycopg" or not url.host or not url.database
            or url.query.get("sslmode") not in ("require", "verify-full")):
        raise SystemExit("An explicit TLS PostgreSQL target is required.")
    if input("Confirm the intended empty target by typing hostname/database: ") != f"{url.host}/{url.database}":
        raise SystemExit("Target confirmation failed.")
    try:
        email = input("Demo viewer email: ")
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            password = getpass.getpass("Viewer password (15–256 characters): ")
            if password != getpass.getpass("Confirm viewer password: "):
                raise SystemExit("Passwords do not match.")
        viewer = CreateUser(email=email, password=password, role="VIEWER")
        with SessionLocal() as db:
            seed(db, viewer)
    except (ValidationError, ValueError, SQLAlchemyError, OSError, EOFError,
            getpass.GetPassWarning, csv.Error):
        raise SystemExit("Setup stopped. Check viewer input, samples, migrations and empty database.") from None
    print("Created one viewer, two sample batches and one comparison.")


if __name__ == "__main__":
    main()
