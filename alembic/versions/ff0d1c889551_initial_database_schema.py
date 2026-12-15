"""Initial database schema."""

from alembic import op
import sqlalchemy as sa

revision = "ff0d1c889551"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "transactions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("transaction_reference", sa.String(100), nullable=False),
        sa.Column("source", sa.String(50), nullable=False),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("transaction_date", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now())
    )

    op.create_index("ix_transactions_id", "transactions", ["id"])
    op.create_index(
        "ix_transactions_transaction_reference",
        "transactions",
        ["transaction_reference"]
    )

    op.create_table(
        "reconciliation_results",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("transaction_reference", sa.String(100), nullable=False),
        sa.Column("status", sa.String(50), nullable=False)
    )

    op.create_index(
        "ix_reconciliation_results_id",
        "reconciliation_results",
        ["id"]
    )

    op.create_index(
        "ix_reconciliation_results_transaction_reference",
        "reconciliation_results",
        ["transaction_reference"]
    )


def downgrade():
    op.drop_table("reconciliation_results")
    op.drop_table("transactions")