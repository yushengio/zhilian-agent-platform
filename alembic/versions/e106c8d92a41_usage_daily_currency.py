"""费用日汇总保留币种；旧派生记录的币种不可推断。"""

import sqlalchemy as sa

from alembic import op

revision = "e106c8d92a41"
down_revision = "c7f78fe3a102"
branch_labels = None
depends_on = None

DIMENSIONS = ["stat_date", "source", "kind", "agent_id", "model_id", "user_id"]
MEASURES = [
    "call_count",
    "success_count",
    "error_count",
    "prompt_tokens",
    "completion_tokens",
    "total_tokens",
    "cost",
    "latency_ms_sum",
    "first_token_ms_sum",
    "first_token_count",
]


def upgrade():
    # 原始账单不变；旧派生费用不以当前模型币种冒充历史事实。
    op.add_column(
        "usage_daily_stats",
        sa.Column("currency", sa.String(10), nullable=False, server_default="UNKNOWN"),
    )
    op.drop_constraint("uq_usage_daily_dimensions", "usage_daily_stats", type_="unique")
    op.create_unique_constraint(
        "uq_usage_daily_dimensions", "usage_daily_stats", DIMENSIONS + ["currency"]
    )


def downgrade():
    # 回到旧结构前合并各币种派生行，保留计数/数值；原始分币种账单完整保留。
    # 旧程序无法表达币种，降级后的金额不得视为可比较的真实总额。
    fields = DIMENSIONS + ["id", "model_name", "created_at", "updated_at"] + MEASURES
    projection = (
        DIMENSIONS
        + [
            "MIN(id) AS id",
            "MAX(model_name) AS model_name",
            "MIN(created_at) AS created_at",
            "MAX(updated_at) AS updated_at",
        ]
        + [f"SUM({name}) AS {name}" for name in MEASURES]
    )
    op.execute(
        sa.text(
            "CREATE TEMPORARY TABLE cg_usage_currency_rollback AS SELECT "
            + ", ".join(projection)
            + " FROM usage_daily_stats GROUP BY "
            + ", ".join(DIMENSIONS)
        )
    )
    op.execute(sa.text("DELETE FROM usage_daily_stats"))
    names = ", ".join(fields)
    op.execute(
        sa.text(
            f"INSERT INTO usage_daily_stats ({names}) SELECT {names} FROM cg_usage_currency_rollback"
        )
    )
    op.execute(sa.text("DROP TEMPORARY TABLE cg_usage_currency_rollback"))
    op.drop_constraint("uq_usage_daily_dimensions", "usage_daily_stats", type_="unique")
    op.drop_column("usage_daily_stats", "currency")
    op.create_unique_constraint(
        "uq_usage_daily_dimensions", "usage_daily_stats", DIMENSIONS
    )
