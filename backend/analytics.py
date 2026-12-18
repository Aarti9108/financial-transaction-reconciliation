"""Read-only aggregates and CSV reporting for saved reconciliation runs."""

from collections import defaultdict
from itertools import zip_longest
import csv
import io
import json
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

from sqlalchemy import BigInteger, func, select
from sqlalchemy.orm import Session

from backend.reconciliation import as_utc, reconcile_transactions
from backend.models import ImportBatch, ReconciliationResult, ReconciliationRun, Transaction


def rates(matched: int, discrepancies: int, total: int):
    return {
        "match_rate": round(100 * matched / total, 2) if total else 0.0,
        "discrepancy_rate": round(100 * discrepancies / total, 2) if total else 0.0,
    }


def dashboard(db: Session):
    # Independent counts avoid multiplying transaction rows by the number of runs.
    counts = select(
        select(func.count(Transaction.id)).scalar_subquery().label("total_transactions"),
        select(func.count(ImportBatch.id)).scalar_subquery().label("total_import_batches"),
        select(func.count(ReconciliationRun.id)).scalar_subquery().label("total_reconciliation_runs"),
    ).subquery()
    # Left join keeps the single counts row even before the first run.
    latest = (
        select(ReconciliationRun.id)
        .order_by(ReconciliationRun.created_at.desc(), ReconciliationRun.id.desc())
        .limit(1).correlate(None).scalar_subquery()
    )
    transactions, batches, runs, run = db.execute(
        select(counts, ReconciliationRun)
        .select_from(counts)
        .outerjoin(ReconciliationRun, ReconciliationRun.id == latest)
    ).one()
    percentages = (
        rates(run.matched_count, run.discrepancy_count, run.total_references)
        if run else rates(0, 0, 0)
    )
    return {
        "total_transactions": transactions,
        "total_import_batches": batches,
        "total_reconciliation_runs": runs,
        "latest_run": run,
        **percentages,
    }


def run_statistics(db: Session, run: ReconciliationRun):
    distribution = db.execute(
        select(ReconciliationResult.status, func.count())
        .where(ReconciliationResult.run_id == run.id, ReconciliationResult.status != "MATCHED")
        .group_by(ReconciliationResult.status)
    )
    sources = db.execute(
        select(Transaction.batch_id, func.count(), func.count(Transaction.transaction_reference.distinct()))
        .where(Transaction.batch_id.in_([run.source_a_batch_id, run.source_b_batch_id]))
        .group_by(Transaction.batch_id)
    )
    counts = {batch: (rows, refs) for batch, rows, refs in sources}

    def source(batch_id):
        rows, refs = counts.get(batch_id, (0, 0))
        return {
            "batch_id": batch_id,
            "transaction_count": rows,
            "distinct_references": refs,
            "duplicate_rows": rows - refs,
            "missing_references": run.total_references - refs,
        }

    return {
        "run_id": run.id,
        "total_references": run.total_references,
        "matched_count": run.matched_count,
        "unmatched_count": run.discrepancy_count,
        **rates(run.matched_count, run.discrepancy_count, run.total_references),
        "discrepancy_distribution": {status: count for status, count in distribution},
        "source_a": source(run.source_a_batch_id),
        "source_b": source(run.source_b_batch_id),
    }


def daily_trends(db: Session, start: date | None, end: date | None, skip: int, limit: int):
    created = ReconciliationRun.created_at
    utc = func.timezone("UTC", created) if db.get_bind().dialect.name == "postgresql" else created
    day = func.date(utc)
    query = select(
        day, func.count(), func.sum(ReconciliationRun.total_references),
        func.sum(ReconciliationRun.matched_count), func.sum(ReconciliationRun.discrepancy_count),
    )
    if start:
        query = query.where(created >= datetime.combine(start, time.min, timezone.utc))
    if end and end < date.max:
        query = query.where(created < datetime.combine(end + timedelta(days=1), time.min, timezone.utc))
    rows = db.execute(query.group_by(day).order_by(day).offset(skip).limit(limit))
    return [
        {
            "day": day_value, "run_count": runs, "reference_checks": checks,
            "matched_count": matched, "discrepancy_count": discrepancies,
            **rates(matched, discrepancies, checks),
        }
        for day_value, runs, checks, matched, discrepancies in rows
    ]


def transaction_groups(db: Session, skip: int, limit: int, source, status, currency):
    dimensions = (Transaction.source, Transaction.status, Transaction.currency)
    # Sum integer cents to avoid SQLite floating-point summation drift.
    cents = func.round(Transaction.amount * 100).cast(BigInteger)
    query = select(*dimensions, func.count(), func.sum(cents))
    for column, value in zip(dimensions, (source, status, currency)):
        if value is not None:
            query = query.where(column == value)
    rows = db.execute(query.group_by(*dimensions).order_by(*dimensions).offset(skip).limit(limit))
    return [
        {
            "source": name, "status": state, "currency": code,
            "transaction_count": count, "total_amount": Decimal(total).scaleb(-2),
        }
        for name, state, code, count, total in rows
    ]


def spreadsheet_cell(value: str) -> str:
    # CSV quoting alone does not prevent spreadsheets from evaluating formulas.
    index = 0
    while index < len(value) and (value[index].isspace() or value[index] == "\ufeff"):
        index += 1
    if value.startswith(("\t", "\r", "\n")) or value[index:index + 1] in (
        "=", "+", "-", "@", "＝", "＋", "－", "＠",
    ):
        return "'" + value
    return value


def export_results(db: Session, run_id: int, status: str | None):
    query = select(
        ReconciliationResult.transaction_reference, ReconciliationResult.status,
        ReconciliationResult.details,
    ).where(ReconciliationResult.run_id == run_id).order_by(ReconciliationResult.id)
    if status is not None:
        query = query.where(ReconciliationResult.status == status)

    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, quoting=csv.QUOTE_ALL)
    writer.writerow(["run_id", "transaction_reference", "status", "details"])
    with db.execute(query.execution_options(yield_per=250)) as rows:
        for reference, outcome, details in rows:
            writer.writerow([
                run_id, spreadsheet_cell(reference), spreadsheet_cell(outcome),
                json.dumps(details, ensure_ascii=False, separators=(",", ":")) if details and outcome != "MATCHED" else "",
            ])
            if buffer.tell() >= 65536:
                yield buffer.getvalue()
                buffer.seek(0)
                buffer.truncate()
    if buffer.tell():
        yield buffer.getvalue()



def detailed_rows(db, run, rows):
    """Read immutable snapshots first. Reconstruct only unambiguous legacy matches."""
    legacy = [r.transaction_reference for r in rows if r.status == "MATCHED" and not r.details]
    grouped = defaultdict(list)
    if legacy:
        ids = (run.source_a_batch_id, run.source_b_batch_id)
        statement = select(
            Transaction.batch_id, Transaction.id.label("transaction_id"),
            Transaction.transaction_reference, Transaction.source, Transaction.amount,
            Transaction.currency, Transaction.status, Transaction.transaction_date,
            Transaction.created_at,
        ).where(Transaction.batch_id.in_(ids), Transaction.transaction_reference.in_(legacy))
        for tx in db.execute(statement).mappings():
            grouped[tx.batch_id, tx.transaction_reference].append(tx)

    for row in rows:
        ref = row.transaction_reference
        details = row.details
        if not details and row.status == "MATCHED":
            a, b = (grouped[batch, ref] for batch in ids)
            if (len(a) == len(b) == 1 and all(
                    t.created_at and as_utc(t.created_at) <= as_utc(run.created_at) for t in a + b)):
                pair = reconcile_transactions(a, b, include_details=True)[0]
                if pair["status"] == "MATCHED":
                    details = dict(pair["details"], recovered=True)
        yield dict(id=row.id, run_id=run.id, transaction_reference=ref,
                   status=row.status, details=details)


def analyst_export(db, run, status):
    """One line per occurrence. Duplicate positions do not imply a pairing."""
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, quoting=csv.QUOTE_ALL)
    fields = ["source", "transaction_id", "amount", "currency", "status", "transaction_date"]
    writer.writerow(["run_id", "transaction_reference", "result_status", "detail_origin",
                     "occurrence", "a_batch_id", "b_batch_id",
                     *[side + "_" + f for side in ("a", "b") for f in fields],
                     "amount_difference_a_minus_b"])
    query = select(ReconciliationResult).where(ReconciliationResult.run_id == run.id)
    if status:
        query = query.where(ReconciliationResult.status == status)
    last = 0
    while True:
        rows = db.scalars(query.where(ReconciliationResult.id > last)
                          .order_by(ReconciliationResult.id).limit(250)).all()
        if not rows:
            break
        last = rows[-1].id
        for row in detailed_rows(db, run, rows):
            details = row["details"] or {}
            a, b = details.get("source_a", []), details.get("source_b", [])
            origin = ("recovered" if details.get("recovered") else
                      "snapshot" if details else "unavailable")
            difference = ""
            if len(a) == len(b) == 1 and a[0]["currency"] == b[0]["currency"]:
                difference = format(Decimal(a[0]["amount"]) - Decimal(b[0]["amount"]), ".2f")
            for i, (left, right) in enumerate(zip_longest(a or [{}], b, fillvalue={}), 1):
                values = [spreadsheet_cell(str(record.get(field) or ""))
                          for record in (left, right) for field in fields]
                writer.writerow([run.id, spreadsheet_cell(row["transaction_reference"]),
                                 spreadsheet_cell(row["status"]), origin, i,
                                 run.source_a_batch_id, run.source_b_batch_id, *values, difference])
        yield buffer.getvalue()
        buffer.seek(0)
        buffer.truncate()
    if buffer.tell():
        yield buffer.getvalue()
