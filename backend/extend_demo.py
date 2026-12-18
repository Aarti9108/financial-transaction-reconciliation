"""Extend only Ledgerly's original demo. Run offline from the project root."""
import argparse
import csv
import hashlib
import io
import os
import random
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from sqlalchemy import func, select, text
from sqlalchemy.engine import make_url

from backend import analytics
from backend.models import ImportBatch, ReconciliationResult, ReconciliationRun, Transaction
from backend.reconciliation import reconcile_transactions
from backend.schemas import TransactionCreate


VOLUMES = ((76,), (84, 90), (112,), (99, 103), (87,), (73, 78), (108,))
SAMPLES = Path(__file__).resolve().parents[1] / "sample-data"


def check_seed(db):
    expected = ((ImportBatch, 2), (Transaction, 23), (ReconciliationRun, 1),
                (ReconciliationResult, 12))
    for model, count in expected:
        if db.scalar(select(func.count()).select_from(model)) != count:
            raise SystemExit("Expected only the original demo. Already extended or unexpected data.")
    run = db.scalars(select(ReconciliationRun)).one()
    if (run.total_references, run.matched_count, run.discrepancy_count) != (12, 5, 7):
        raise SystemExit("Unexpected original run.")
    for batch_id, name in ((run.source_a_batch_id, "bank.csv"),
                           (run.source_b_batch_id, "gateway.csv")):
        batch = db.get(ImportBatch, batch_id)
        data = (SAMPLES / name).read_bytes().replace(b"\r\n", b"\n")
        hashes = {hashlib.sha256(raw).hexdigest() for raw in (data, data.replace(b"\n", b"\r\n"))}
        if batch.filename != name or batch.file_hash not in hashes:
            raise SystemExit("Unexpected sample batch.")
        rows = list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))
        stored = db.scalars(select(Transaction).where(Transaction.batch_id == batch_id)
                            .order_by(Transaction.id)).all()
        if (batch.transaction_count != len(rows) or len(stored) != len(rows)
                or any(TransactionCreate.model_validate(t, from_attributes=True)
                       != TransactionCreate.model_validate(r) for t, r in zip(stored, rows))):
            raise SystemExit("Original sample transactions differ.")
    return run


def sources(number, volume, at):
    rng = random.Random(number)
    bank, gateway = [], []
    for i in range(volume):
        currency = "INR" if i % 3 else "USD"
        row = dict(transaction_reference=f"DEMO-{number:02d}-{i+1:04d}",
                   amount=Decimal(rng.randint(1000, 950000 if currency == "INR" else 65000)) / 100,
                   currency=currency, status="PENDING" if i % 41 == 40 else "SUCCESS",
                   transaction_date=at - timedelta(minutes=volume-i+5))
        a, b = dict(row, source="Bank"), dict(row, source="Gateway")
        if i == 0:
            b["amount"] += Decimal("12.50")
        elif i == 1:
            b["status"] = "FAILED"
        elif i == 2:
            b["transaction_date"] -= timedelta(days=1)
        elif i == 3:
            b["currency"] = "INR"
        elif i == 4:
            bank.append(a.copy())
        if i != 5:
            bank.append(a)
        if i != 6:
            gateway.append(b)
    return bank, gateway


def insert_batch(db, number, rows, at):
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    batch = ImportBatch(filename=f"demo-{number:02d}-{rows[0]['source'].lower()}.csv",
                        file_hash=hashlib.sha256(buffer.getvalue().encode()).hexdigest(),
                        transaction_count=len(rows), created_at=at)
    db.add(batch)
    db.flush()
    records = [Transaction(**row, batch_id=batch.id, created_at=at) for row in rows]
    db.add_all(records)
    db.flush()
    for row, record in zip(rows, records):
        row["transaction_id"] = record.id
    return batch.id


def extend(db, apply):
    if apply:
        db.execute(text("LOCK TABLE import_batches, transactions, reconciliation_runs, "
                        "reconciliation_results IN SHARE ROW EXCLUSIVE MODE NOWAIT"))
    else:
        db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
    seed = check_seed(db)
    now = db.scalar(select(func.now())).astimezone(timezone.utc)
    original = seed.created_at.astimezone(timezone.utc)
    if original >= now:
        raise SystemExit("Unexpected future seed timestamp.")
    days = [now.date() - timedelta(days=i) for i in reversed(range(7))]
    days[0] = min(days[0], original.date())
    totals = {day: [0, 0] for day in days}
    totals[original.date()] = [12, 5]
    number, count = 0, 23
    for day, volumes in zip(days, VOLUMES):
        for slot, volume in enumerate(volumes):
            number += 1
            at = now if day == now.date() else datetime(
                day.year, day.month, day.day, 11 + 6 * slot, tzinfo=timezone.utc)
            sides = sources(number, volume, at)
            count += sum(map(len, sides))
            if apply:
                a, b = [insert_batch(db, number, rows, at - timedelta(minutes=1)) for rows in sides]
            results = reconcile_transactions(*sides, include_details=apply)
            matched = sum(r["status"] == "MATCHED" for r in results)
            if (len(results) != volume or len({r["status"] for r in results}) != 8
                    or not 90 * volume <= matched * 100 <= 99 * volume):
                raise SystemExit("Generated outcomes outside demo limits.")
            totals[day][0] += volume
            totals[day][1] += matched
            if apply:
                run = ReconciliationRun(source_a_batch_id=a, source_b_batch_id=b, created_at=at,
                                        total_references=volume, matched_count=matched,
                                        discrepancy_count=volume - matched)
                db.add(run)
                db.flush()
                db.add_all(ReconciliationResult(run_id=run.id, **result) for result in results)
    if apply:
        db.flush()
        summary = analytics.dashboard(db)
        trend = analytics.daily_trends(db, None, None, 0, 10)
        if (summary["total_transactions"] != count or summary["total_reconciliation_runs"] != number + 1
                or summary["latest_run"].id != run.id
                or {r["day"]: [r["reference_checks"], r["matched_count"]] for r in trend} != totals):
            raise SystemExit("Analytics check failed. Rolling back.")
    print(f"Projected totals: {number+1} runs, {count} rows, {len(days)} active UTC days.")
    for day, (checks, matches) in totals.items():
        print(day, f"{matches}/{checks} matched")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    for action in ("--dry-run", "--apply", "--refresh-cache"):
        mode.add_argument(action, action="store_true")
    parser.add_argument("--confirm", required=True, help="Direct hostname/database")
    args = parser.parse_args()
    if os.getenv("PYTHON_DOTENV_DISABLED") != "1":
        raise SystemExit("Disable dotenv and set explicit connection variables.")
    url = make_url(os.environ["DATABASE_URL"])
    if (not url.host or not url.database or "-pooler." in url.host
            or url.drivername not in ("postgresql", "postgresql+psycopg")
            or args.confirm != f"{url.host}/{url.database}"
            or url.query.get("sslmode") not in ("require", "verify-full")
            or set(url.query) - {"sslmode", "sslrootcert", "channel_binding"}):
        raise SystemExit("Check the direct TLS target and hostname/database confirmation.")
    from backend.database import SessionLocal
    if not args.dry_run:
        if not os.getenv("REDIS_PREFIX") or not os.getenv("REDIS_URL", "").startswith("rediss://"):
            raise SystemExit("Set the deployed REDIS_PREFIX and TLS REDIS_URL.")
        from backend import redis_store
        if not redis_store.available():
            raise SystemExit("Redis unavailable. No changes made.")
    if not args.refresh_cache:
        with SessionLocal.begin() as db:
            extend(db, args.apply)
        if args.dry_run:
            print("Read-only preview complete.")
            return
        print("Database committed.")
    if not redis_store.invalidate("summary", "transactions", "trends", "run"):
        raise SystemExit("Cache invalidation failed. Retry --refresh-cache only.")
    print("Analytics cache invalidated.")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        raise SystemExit("Extension stopped. Verify target, database and cache state before retrying.") from None
