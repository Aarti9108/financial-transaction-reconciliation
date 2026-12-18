import csv
import hashlib
import io
import logging
from datetime import date
from typing import Literal

from fastapi import Response, APIRouter, FastAPI, Depends, HTTPException, UploadFile, File, Query, Request
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from backend import analytics, auth, redis_store
from backend.database import get_db
from backend.models import ImportBatch, Transaction, ReconciliationResult, ReconciliationRun
from backend.reconciliation import reconcile_transactions
from backend.schemas import (
    BatchReconciliationRequest,
    DailyTrend,
    DashboardSummary,
    RunAnalytics,
    TransactionGroup,
    ImportBatchResponse,
    ReconciliationResultResponse,
    ReconciliationStatus,
    RunResponse,
    RunResultResponse,
    TransactionCreate,
    TransactionResponse,
    ReconciliationRequest,
)

app = FastAPI(
    title="Financial Reconciliation System",
    description="API for financial transaction reconciliation",
    version="1.0.0"
)


logger = logging.getLogger(__name__)
app.add_middleware(
    CORSMiddleware, allow_origins=auth.CORS_ORIGINS,
    allow_credentials=True, allow_methods=["GET", "POST", "PATCH"],
    allow_headers=["Authorization", "Content-Type", "X-Ledgerly"],
    expose_headers=["X-Page-Offset", "X-Total-Count"],
)
app.include_router(auth.router)
business = APIRouter(dependencies=[Depends(auth.business_access)])


def safe_issues(errors, login=False):
    messages = {
        "email": "Enter a valid email address.",
        "password": ("Enter your password (up to 256 characters)." if login else
                     "Use 15–256 characters including at least one non-space character."),
        "role": "Choose ADMIN, ANALYST or VIEWER.",
        "is_active": "Select active or inactive.",
        "transaction_reference": "Enter a reference of 1–100 characters.",
        "source": "Enter a source of 1–50 characters.",
        "currency": "Choose INR, USD, GBP or EUR.",
        "amount": "Use a positive amount up to 9999999999.99 with at most two decimal places.",
        "status": "Choose SUCCESS, FAILED or PENDING.",
        "transaction_date": "Enter a valid ISO date or timestamp. Zone-free dates use UTC.",
        "file": "Choose a CSV file.",
        "limit": "Select a valid page size.",
        "skip": "Use a non-negative page offset.",
        "source_a_batch_id": "Select a valid first batch.",
        "source_b_batch_id": "Select a valid second batch.",
    }
    issues = []
    for error in errors[:8]:
        location = error.get("loc") or ["request"]
        field = location[-1] if location[-1] in messages else "request"
        message = messages.get(field, "Check the required fields and remove unsupported values.")
        if error["type"] == "missing" and field != "request":
            message = f"{field.replace('_', ' ').capitalize()} is required."
        elif field == "status" and location[0] == "query":
            message = "Choose a supported status filter."
        issues.append({"field": field, "message": message})
    return issues


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    issues = safe_issues(exc.errors(), request.scope.get("endpoint") is auth.login)
    return JSONResponse(status_code=422, content={
        "detail": " ".join(dict.fromkeys(issue["message"] for issue in issues)),
        "issues": issues,
    })


@app.exception_handler(SQLAlchemyError)
async def database_error(request: Request, exc: SQLAlchemyError):
    logger.error("Database operation failed")
    return JSONResponse(status_code=500, content={"detail": "Database operation failed."})


@app.get("/")
def home():
    return {"message": "Financial Reconciliation System is running!"}


@app.get("/health")
def health_check(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
        connected = redis_store.available()
        return {
            "status": "healthy" if connected else "degraded",
            "redis": "connected" if connected else "unavailable",
        }

    except SQLAlchemyError:
        logger.error("Database health check failed")
        raise HTTPException(
            status_code=503,
            detail="Database connection unavailable."
        )


@business.post("/transactions", response_model=TransactionResponse, status_code=201)
def create_transaction(
    transaction: TransactionCreate,
    db: Session = Depends(get_db)
):
    new_transaction = Transaction(**transaction.model_dump())

    try:
        db.add(new_transaction)
        db.commit()
        redis_store.invalidate("transactions", "summary")
        db.refresh(new_transaction)
        return new_transaction
    except SQLAlchemyError:
        db.rollback()
        logger.error("Transaction creation failed")
        raise HTTPException(
            status_code=500,
            detail="Failed to save transaction."
        )



def validate_pagination(skip: int, limit: int) -> None:
    if skip < 0:
        raise HTTPException(
            status_code=400,
            detail="Skip cannot be negative"
        )

    if limit < 1 or limit > 500:
        raise HTTPException(
            status_code=400,
            detail="Limit must be between 1 and 500"
        )


@business.get("/import-batches", response_model=list[ImportBatchResponse])
def get_import_batches(skip: int = 0, limit: int = 100, db: Session = Depends(get_db)):
    validate_pagination(skip, limit)
    return (
        db.query(ImportBatch)
        .order_by(ImportBatch.created_at.desc().nulls_last(), ImportBatch.id.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )


@business.get("/transactions", response_model=list[TransactionResponse])
def get_transactions(
    skip: int = 0,
    limit: int = 100,
    reference: str | None = None,
    status: str | None = None,
    source: str | None = None,
    db: Session = Depends(get_db)
):
    validate_pagination(skip, limit)
    query = db.query(Transaction)

    if reference:
        query = query.filter(
            Transaction.transaction_reference.ilike(f"%{reference.strip()}%")
        )

    if status:
        normalized_status = status.strip().upper()
        if normalized_status not in {"SUCCESS", "FAILED", "PENDING"}:
            raise HTTPException(
                status_code=400,
                detail="Invalid status. Use SUCCESS, FAILED, or PENDING."
            )
        query = query.filter(Transaction.status == normalized_status)

    if source:
        query = query.filter(
            Transaction.source.ilike(f"%{source.strip()}%")
        )

    return (
        query.order_by(Transaction.id.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )


def load_batch_sources(request: BatchReconciliationRequest, db: Session):
    a, b = request.source_a_batch_id, request.source_b_batch_id
    if a == b:
        raise HTTPException(400, "Select two different import batches.")

    # An outer join distinguishes an empty batch from a missing batch in one read.
    statement = (
        select(
            ImportBatch.id.label("batch_id"),
            Transaction.id.label("transaction_id"),
            Transaction.source,
            Transaction.transaction_reference,
            Transaction.amount,
            Transaction.currency,
            Transaction.status,
            Transaction.transaction_date,
        )
        .outerjoin(Transaction, Transaction.batch_id == ImportBatch.id)
        .where(ImportBatch.id.in_([a, b]))
        .order_by(Transaction.id)
    )
    batches = {}
    for row in db.execute(statement).mappings():
        records = batches.setdefault(row["batch_id"], [])
        if row["transaction_reference"] is not None:
            records.append(row)

    for batch_id in (a, b):
        if batch_id not in batches:
            raise HTTPException(404, f"Import batch {batch_id} does not exist.")
    for batch_id in (a, b):
        if not batches[batch_id]:
            raise HTTPException(400, f"Import batch {batch_id} is empty.")

    return batches[a], batches[b]


@business.post("/reconcile/batches", response_model=list[ReconciliationResultResponse])
def reconcile_batches(request: BatchReconciliationRequest, db: Session = Depends(get_db)):
    return reconcile_transactions(*load_batch_sources(request, db))


@business.post("/reconciliation-runs", response_model=RunResponse, status_code=201)
def create_run(request: BatchReconciliationRequest, db: Session = Depends(get_db)):
    try:
        with db.begin():
            sources = load_batch_sources(request, db)
            results = reconcile_transactions(*sources, include_details=True)
            matched = sum(result["status"] == "MATCHED" for result in results)
            run = ReconciliationRun(
                **request.model_dump(),
                total_references=len(results),
                matched_count=matched,
                discrepancy_count=len(results) - matched,
            )
            db.add(run)
            db.flush()
            db.add_all(ReconciliationResult(run_id=run.id, **result) for result in results)
            summary = RunResponse.model_validate(run)
        redis_store.invalidate("summary", "trends")
        return summary
    except SQLAlchemyError as exc:
        logger.error("Reconciliation run creation failed")
        raise HTTPException(500, "Failed to save reconciliation run.") from exc


@business.get("/reconciliation-runs", response_model=list[RunResponse])
def list_runs(skip: int = 0, limit: int = 100, db: Session = Depends(get_db)):
    validate_pagination(skip, limit)
    return (
        db.query(ReconciliationRun)
        .order_by(ReconciliationRun.created_at.desc(), ReconciliationRun.id.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )


@business.get("/reconciliation-runs/{run_id}", response_model=RunResponse)
def get_run(run_id: int, db: Session = Depends(get_db)):
    run = db.get(ReconciliationRun, run_id)
    if run is None:
        raise HTTPException(404, "Reconciliation run not found.")
    return run


@business.get("/reconciliation-runs/{run_id}/results", response_model=list[RunResultResponse],
              response_model_exclude_unset=True)
def list_run_results(
    run_id: int,
    response: Response,
    status: ReconciliationStatus | None = None,
    skip: int = 0,
    limit: int = 100,
    reference: str = Query("", max_length=100),
    discrepancies: bool = False,
    detailed: bool = False,
    focus_id: int | None = Query(None, gt=0),
    db: Session = Depends(get_db),
):
    validate_pagination(skip, limit)
    run = get_run(run_id, db)
    query = db.query(ReconciliationResult).filter_by(run_id=run_id)
    if discrepancies:
        query = query.filter(ReconciliationResult.status != "MATCHED")
    if status is not None:
        query = query.filter_by(status=status)
    if reference.strip():
        query = query.filter(ReconciliationResult.transaction_reference.icontains(
            reference.strip(), autoescape=True))
    if focus_id is not None:
        if not query.filter_by(id=focus_id).count():
            raise HTTPException(404, "Result is not in this selection.")
        position = query.filter(ReconciliationResult.id < focus_id).count()
        skip = position // limit * limit
    response.headers["X-Page-Offset"] = str(skip)
    response.headers["X-Total-Count"] = str(query.count())
    rows = query.order_by(ReconciliationResult.id).offset(skip).limit(limit).all()
    if detailed:
        return analytics.detailed_rows(db, run, rows)
    # Keep the original discrepancy-only representation for existing consumers.
    return [dict(id=row.id, run_id=run_id, transaction_reference=row.transaction_reference,
                 status=row.status, details=None if row.status == "MATCHED" else row.details)
            for row in rows]


@business.get("/analytics/summary", response_model=DashboardSummary)
def dashboard_summary(db: Session = Depends(get_db)):
    """Rates are percentages of references in the latest saved run only."""
    return redis_store.cached("summary", (), lambda: analytics.dashboard(db))


@business.get("/analytics/runs/{run_id}", response_model=RunAnalytics)
def run_analytics(run_id: int, db: Session = Depends(get_db)):
    """Duplicate rows count occurrences beyond the first in each source batch."""
    return redis_store.cached("run", (run_id,), lambda: analytics.run_statistics(db, get_run(run_id, db)))


@business.get("/analytics/trends", response_model=list[DailyTrend])
def reconciliation_trends(
    start_date: date | None = None,
    end_date: date | None = None,
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
):
    """Daily run activity, inclusive UTC dates. Repeated runs count as additional checks."""
    validate_pagination(skip, limit)
    if start_date and end_date and start_date > end_date:
        raise HTTPException(400, "start_date cannot be after end_date.")
    params = (start_date, end_date, skip, limit)
    return redis_store.cached("trends", params, lambda: analytics.daily_trends(db, *params))


@business.get("/analytics/transactions", response_model=list[TransactionGroup])
def transaction_analytics(
    source: str | None = Query(None, min_length=1, max_length=50, pattern=r"\S"),
    status: Literal["SUCCESS", "PENDING", "FAILED"] | None = None,
    currency: Literal["INR", "USD", "EUR", "GBP"] | None = None,
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
):
    """One row per source, transaction status and currency, including manual entries."""
    validate_pagination(skip, limit)
    params = (skip, limit, source, status, currency)
    return redis_store.cached("transactions", params, lambda: analytics.transaction_groups(db, *params))


@business.get(
    "/reconciliation-runs/{run_id}/export",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/csv": {"schema": {"type": "string"}}}}},
)
def export_run(run_id: int, status: ReconciliationStatus | None = None,
               layout: Literal["machine", "analyst"] = "machine", db: Session = Depends(get_db)):
    """Structured analyst output or the original JSON-in-CSV format."""
    run = get_run(run_id, db)
    return StreamingResponse(
        (analytics.analyst_export(db, run, status) if layout == "analyst"
         else analytics.export_results(db, run_id, status)),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="reconciliation-{run_id}.csv"'},
    )


@business.post("/reconcile")
def reconcile(
    request: ReconciliationRequest,
    db: Session = Depends(get_db)
):
    source_a = [
        txn.model_dump()
        for txn in request.source_a
    ]

    source_b = [
        txn.model_dump()
        for txn in request.source_b
    ]

    results = reconcile_transactions(source_a, source_b)

    try:
        for result in results:
            db.add(
                ReconciliationResult(
                    transaction_reference=result["transaction_reference"],
                    status=result["status"]
                )
            )

        db.commit()

    except SQLAlchemyError:
        db.rollback()
        logger.error("Reconciliation result persistence failed")
        raise HTTPException(
            status_code=500,
            detail="Failed to save reconciliation results"
        )

    return results

@business.get("/reconciliation-results")
def get_reconciliation_results(db: Session = Depends(get_db)):
    # Keep the original endpoint limited to legacy submissions and its original fields.
    statement = (
        select(
            ReconciliationResult.id,
            ReconciliationResult.transaction_reference,
            ReconciliationResult.status,
        )
        .where(ReconciliationResult.run_id.is_(None))
        .order_by(ReconciliationResult.id.desc())
    )
    return db.execute(statement).mappings().all()
    

MAX_CSV_BYTES = 5 * 1024 * 1024
MAX_CSV_ROWS = 10_000
MAX_CSV_COLUMNS = 50
MAX_CSV_ERRORS = 50


def reject_existing_import(db: Session, file_hash: str) -> None:
    existing = db.query(ImportBatch.id).filter_by(file_hash=file_hash).first()
    # End the read transaction before spending time validating the file.
    db.rollback()
    if existing is not None:
        raise HTTPException(409, "This CSV file has already been imported.")


@business.post("/transactions/import-csv")
def import_transactions_csv(
    file: UploadFile = File(...),
    db: Session = Depends(get_db)
):
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(
            status_code=400,
            detail="Please upload a CSV file."
        )

    try:
        contents = file.file.read(MAX_CSV_BYTES + 1)

        if len(contents) > MAX_CSV_BYTES:
            raise HTTPException(
                status_code=413,
                detail="File size must not exceed 5 MB."
            )

        file_hash = hashlib.sha256(contents).hexdigest()
        reject_existing_import(db, file_hash)

        text_content = contents.decode("utf-8-sig")
        reader = csv.reader(io.StringIO(text_content, newline=""), strict=True)
        headers = next(reader, [])
        if len(headers) > MAX_CSV_COLUMNS:
            raise HTTPException(400, f"CSV cannot exceed {MAX_CSV_COLUMNS} columns.")
        if len(set(headers)) != len(headers):
            raise HTTPException(400, "CSV contains duplicate column names.")

        required_columns = {
            "transaction_reference",
            "source",
            "amount",
            "currency",
            "status",
            "transaction_date",
        }

        if not required_columns.issubset(headers):
            raise HTTPException(
                status_code=400,
                detail={
                    "message": "CSV contains missing required columns. Add " + ", ".join(sorted(required_columns.difference(headers))) + ".",
                    "required_columns": sorted(required_columns),
                }
            )

        transactions = []
        errors = []
        total_errors = 0

        data_rows = (fields for fields in reader if fields)
        for row_number, fields in enumerate(data_rows, start=2):
            if row_number - 1 > MAX_CSV_ROWS:
                raise HTTPException(400, f"CSV cannot exceed {MAX_CSV_ROWS} data rows.")
            if len(fields) != len(headers):
                raise HTTPException(
                    400, f"CSV row {row_number} has {len(fields)} fields, expected {len(headers)}."
                )
            row = dict(zip(headers, fields))
            try:
                transaction = TransactionCreate.model_validate({
                    "transaction_reference": row["transaction_reference"],
                    "source": row["source"],
                    "amount": row["amount"],
                    "currency": row["currency"],
                    "status": row["status"],
                    "transaction_date": row["transaction_date"],
                })

            except ValidationError as exc:
                total_errors += 1
                if len(errors) < MAX_CSV_ERRORS:
                    errors.append({"row": row_number, "issues": safe_issues(exc.errors())})
                continue

            if not total_errors:
                transactions.append(Transaction(**transaction.model_dump()))

        if errors:
            raise HTTPException(
                status_code=422,
                detail={
                    "message": "CSV validation failed. No transactions imported.",
                    "errors": errors,
                    "total_errors": total_errors,
                }
            )

        if not transactions:
            raise HTTPException(
                status_code=400,
                detail="The CSV contains no transactions."
            )

        batch = ImportBatch(
            filename=file.filename[:255],
            file_hash=file_hash,
            transaction_count=len(transactions),
        )
        db.add(batch)
        try:
            # The unique constraint arbitrates simultaneous uploads before any rows are linked.
            db.flush()
        except IntegrityError:
            db.rollback()
            reject_existing_import(db, file_hash)
            raise

        batch_id = batch.id
        for transaction in transactions:
            transaction.batch_id = batch_id

        db.add_all(transactions)
        db.commit()
        redis_store.invalidate("transactions", "summary")

        return {
            "message": "CSV imported successfully.",
            "imported_count": len(transactions),
            "batch_id": batch_id,
        }

    except HTTPException:
        raise

    except csv.Error:
        raise HTTPException(400, "Malformed CSV file.")

    except UnicodeDecodeError:
        raise HTTPException(
            status_code=400,
            detail="CSV must use UTF-8 encoding."
        )

    except SQLAlchemyError:
        db.rollback()
        logger.error("CSV import failed")
        raise HTTPException(
            status_code=500,
            detail="Failed to import transactions."
        )

    finally:
        file.file.close()


app.include_router(business)
