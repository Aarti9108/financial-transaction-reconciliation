"""Revocable refresh sessions. Existing business tables are untouched."""
from alembic import op
import sqlalchemy as sa

revision = "f621cb09e415"
down_revision = "d7e91f3582ca"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "refresh_sessions",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("token_version", sa.Integer(), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("rotated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked", sa.Boolean(), nullable=False),
    )
    for field in ("user_id", "expires_at"):
        op.create_index("ix_refresh_sessions_" + field, "refresh_sessions", [field])


def downgrade():
    op.drop_table("refresh_sessions")
