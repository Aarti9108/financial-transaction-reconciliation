"""Store reconciliation runs and optional result snapshots."""

from alembic import op
import sqlalchemy as sa

revision = "c61e09baf742"
down_revision = "b33ad5874bc6"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "reconciliation_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("source_a_batch_id", sa.Integer(), sa.ForeignKey("import_batches.id"), nullable=False),
        sa.Column("source_b_batch_id", sa.Integer(), sa.ForeignKey("import_batches.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("total_references", sa.Integer(), nullable=False),
        sa.Column("matched_count", sa.Integer(), nullable=False),
        sa.Column("discrepancy_count", sa.Integer(), nullable=False),
    )
    with op.batch_alter_table("reconciliation_results") as batch:
        batch.add_column(sa.Column("run_id", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("details", sa.JSON(), nullable=True))
        batch.create_foreign_key("fk_results_run_id", "reconciliation_runs", ["run_id"], ["id"])
        batch.create_index("ix_reconciliation_results_run_id", ["run_id"])


def downgrade():
    with op.batch_alter_table("reconciliation_results") as batch:
        batch.drop_index("ix_reconciliation_results_run_id")
        batch.drop_constraint("fk_results_run_id", type_="foreignkey")
        batch.drop_column("details")
        batch.drop_column("run_id")
    op.drop_table("reconciliation_runs")
