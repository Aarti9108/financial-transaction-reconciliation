"""Read-only aggregates and CSV reporting for saved reconciliation runs."""

import csv
import io
import json
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

from sqlalchemy import BigInteger, func, select
from sqlalchemy.orm import Session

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
                json.dumps(details, ensure_ascii=False, separators=(",", ":")) if details else "",
            ])
            if buffer.tell() >= 65536:
                yield buffer.getvalue()
                buffer.seek(0)
                buffer.truncate()
    if buffer.tell():
        yield buffer.getvalue()
