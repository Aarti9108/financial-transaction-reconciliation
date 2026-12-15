from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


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
    transaction_date: datetime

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
    created_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class ImportBatchResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    filename: str
    transaction_count: int
    created_at: datetime | None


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
    created_at: datetime
    total_references: int
    matched_count: int
    discrepancy_count: int


class TransactionSnapshot(BaseModel):
    transaction_id: int
    amount: Decimal
    currency: str
    status: str
    transaction_date: datetime


class DiscrepancyDetails(BaseModel):
    source_a_count: int
    source_b_count: int
    source_a: list[TransactionSnapshot]
    source_b: list[TransactionSnapshot]


class RunResultResponse(ReconciliationResultResponse):
    model_config = ConfigDict(from_attributes=True)

    id: int
    run_id: int
    details: DiscrepancyDetails | None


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

    transaction_date: datetime | None = None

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
