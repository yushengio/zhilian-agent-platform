"""usage daily aggregation table

Revision ID: a9e4d9176b21
Revises: 9903938583ea
Create Date: 2026-11-28
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "a9e4d9176b21"
down_revision: Union[str, Sequence[str], None] = "9903938583ea"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "usage_daily_stats",
        sa.Column("stat_date", sa.Date(), nullable=False),
        sa.Column("source", sa.String(30), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("agent_id", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("model_id", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("user_id", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("model_name", sa.String(100), nullable=False, server_default=""),
        sa.Column("call_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("success_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("prompt_tokens", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("completion_tokens", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("total_tokens", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("cost", sa.Numeric(14, 6), nullable=False, server_default="0"),
        sa.Column("latency_ms_sum", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("first_token_ms_sum", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("first_token_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("stat_date", "source", "kind", "agent_id", "model_id", "user_id", name="uq_usage_daily_dimensions"),
    )
    op.create_index("ix_usage_daily_stat_date", "usage_daily_stats", ["stat_date"])


def downgrade() -> None:
    op.drop_index("ix_usage_daily_stat_date", table_name="usage_daily_stats")
    op.drop_table("usage_daily_stats")
