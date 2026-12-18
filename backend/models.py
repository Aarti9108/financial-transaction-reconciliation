
from sqlalchemy import JSON, Boolean, CheckConstraint, Column, Integer, String, Numeric, DateTime, ForeignKey
from sqlalchemy.sql import func
from sqlalchemy.orm import declarative_base

Base = declarative_base()


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('ADMIN', 'ANALYST', 'VIEWER')", name="ck_users_role"),
    )

    id = Column(Integer, primary_key=True)
    email = Column(String(254), nullable=False, unique=True)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(10), nullable=False)
    is_active = Column(Boolean, nullable=False, default=True)
    token_version = Column(Integer, nullable=False, default=1)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class ImportBatch(Base):
    __tablename__ = "import_batches"

    id = Column(Integer, primary_key=True, index=True)
    filename = Column(String(255), nullable=False)
    file_hash = Column(String(64), nullable=False, unique=True)
    transaction_count = Column(Integer, nullable=False)
    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now()
    )

class Transaction(Base):
    __tablename__ = "transactions"

    id = Column(Integer, primary_key=True, index=True)
    batch_id = Column(
    Integer,
    ForeignKey("import_batches.id", name="fk_transactions_batch_id"),
    nullable=True,
    index=True
    )
    transaction_reference = Column(String(100), nullable=False, index=True)
    source = Column(String(50), nullable=False)
    amount = Column(Numeric(12, 2), nullable=False)
    currency = Column(String(3), nullable=False, default="INR")
    status = Column(String(30), nullable=False)
    transaction_date = Column(DateTime(timezone=True), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

class ReconciliationRun(Base):
    __tablename__ = "reconciliation_runs"

    id = Column(Integer, primary_key=True)
    source_a_batch_id = Column(Integer, ForeignKey("import_batches.id"), nullable=False)
    source_b_batch_id = Column(Integer, ForeignKey("import_batches.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    total_references = Column(Integer, nullable=False)
    matched_count = Column(Integer, nullable=False)
    discrepancy_count = Column(Integer, nullable=False)


class ReconciliationResult(Base):
    __tablename__ = "reconciliation_results"

    id = Column(Integer, primary_key=True, index=True)
    run_id = Column(Integer, ForeignKey("reconciliation_runs.id", name="fk_results_run_id"),
                    nullable=True, index=True)
    details = Column(JSON(none_as_null=True), nullable=True)
    transaction_reference = Column(String(100), nullable=False, index=True)
    status = Column(String(50), nullable=False)


class RefreshSession(Base):
    __tablename__ = "refresh_sessions"

    id = Column(String(32), primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    token_version = Column(Integer, nullable=False)
    token_hash = Column(String(64), nullable=False)
    generation = Column(Integer, nullable=False)
    rotated_at = Column(DateTime(timezone=True), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    revoked = Column(Boolean, nullable=False, default=False)
