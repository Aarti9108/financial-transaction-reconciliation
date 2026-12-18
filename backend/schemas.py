from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator


from backend.reconciliation import as_utc

UtcTimestamp = Annotated[datetime, AfterValidator(as_utc)]


class TransactionCreate(BaseModel):
    transaction_reference: str = Field(
        min_length=1,
        max_length=100
    )
    source: str = Field(
        min_length=1,
        max_length=50
    )
    amount: Decimal = Field(
        gt=0,
        max_digits=12,
        decimal_places=2
    )
    currency: Literal["INR", "USD", "EUR", "GBP"] = "INR"
    status: Literal["SUCCESS", "FAILED", "PENDING"]
    transaction_date: UtcTimestamp

    @field_validator("transaction_reference", "source")
    @classmethod
    def strip_whitespace(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field cannot contain only whitespace")
        return value

    @field_validator("currency", "status", mode="before")
    @classmethod
    def normalize_text(cls, value: str) -> str:
        if isinstance(value, str):
            return value.strip().upper()
        return value


class TransactionResponse(TransactionCreate):
    id: int
    batch_id: int | None = None
    created_at: UtcTimestamp | None = None

    model_config = ConfigDict(from_attributes=True)


class ImportBatchResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    filename: str
    transaction_count: int
    created_at: UtcTimestamp | None


class BatchReconciliationRequest(BaseModel):
    source_a_batch_id: int = Field(gt=0, strict=True)
    source_b_batch_id: int = Field(gt=0, strict=True)


ReconciliationStatus = Literal[
    "MATCHED", "DUPLICATE_TRANSACTION", "MISSING_IN_SOURCE_A",
    "MISSING_IN_SOURCE_B", "CURRENCY_MISMATCH", "AMOUNT_MISMATCH",
    "STATUS_MISMATCH", "DATE_MISMATCH",
]


class ReconciliationResultResponse(BaseModel):
    transaction_reference: str
    status: ReconciliationStatus


class RunResponse(BatchReconciliationRequest):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: UtcTimestamp
    total_references: int
    matched_count: int
    discrepancy_count: int


class TransactionSnapshot(BaseModel):
    source: str | None = None
    transaction_id: int
    amount: Decimal
    currency: str
    status: str
    transaction_date: UtcTimestamp


class DiscrepancyDetails(BaseModel):
    recovered: bool | None = None
    source_a_count: int
    source_b_count: int
    source_a: list[TransactionSnapshot]
    source_b: list[TransactionSnapshot]


class RunResultResponse(ReconciliationResultResponse):
    model_config = ConfigDict(from_attributes=True)

    id: int
    run_id: int
    details: DiscrepancyDetails | None


class ReconciliationRates(BaseModel):
    match_rate: float
    discrepancy_rate: float


class DashboardSummary(ReconciliationRates):
    total_transactions: int
    total_import_batches: int
    total_reconciliation_runs: int
    latest_run: RunResponse | None


class SourceStatistics(BaseModel):
    batch_id: int
    transaction_count: int
    distinct_references: int
    duplicate_rows: int
    missing_references: int


class RunAnalytics(ReconciliationRates):
    run_id: int
    total_references: int
    matched_count: int
    unmatched_count: int
    discrepancy_distribution: dict[ReconciliationStatus, int]
    source_a: SourceStatistics
    source_b: SourceStatistics


class DailyTrend(ReconciliationRates):
    day: date
    run_count: int
    reference_checks: int
    matched_count: int
    discrepancy_count: int


class TransactionGroup(BaseModel):
    source: str
    status: str
    currency: str
    transaction_count: int
    total_amount: Decimal


class ReconciliationTransaction(BaseModel):
    transaction_reference: str = Field(
        min_length=1,
        max_length=100
    )
    amount: Decimal = Field(
        gt=0,
        max_digits=12,
        decimal_places=2
    )
    
    currency: Literal["INR", "USD", "EUR", "GBP"] = "INR"
    
    status: Literal["SUCCESS", "FAILED", "PENDING"]

    transaction_date: UtcTimestamp | None = None

    @field_validator("transaction_reference")
    @classmethod
    def validate_reference(cls, value: str) -> str:
        value = value.strip()

        if not value:
            raise ValueError(
                "Transaction reference cannot be empty"
            )

        return value

    @field_validator("status", "currency", mode="before")
    @classmethod
    def normalize_status(cls, value: str) -> str:
        if isinstance(value, str):
            return value.strip().upper()

        return value


class ReconciliationRequest(BaseModel):
    source_a: list[ReconciliationTransaction]
    source_b: list[ReconciliationTransaction]
