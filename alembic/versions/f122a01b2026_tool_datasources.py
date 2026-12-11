"""tool datasources

Revision ID: f122a01b2026
Revises: f111a01b2026
Create Date: 2026-12-11 00:18:50.980219

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# 新数据源表：只在测试库验收，不改写历史迁移。
revision: str = "f122a01b2026"
down_revision: Union[str, Sequence[str], None] = "f111a01b2026"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """创建只写密码的数据源表。"""
    op.create_table(
        "tool_datasources",
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("host", sa.String(length=253), nullable=False),
        sa.Column("port", sa.Integer(), server_default="3306", nullable=False),
        sa.Column("database", sa.String(length=64), nullable=False),
        sa.Column("username", sa.String(length=100), nullable=False),
        sa.Column(
            "password", sa.Text(), server_default=sa.text("('')"), nullable=False
        ),
        sa.Column(
            "status", sa.String(length=20), server_default="enabled", nullable=False
        ),
        sa.Column("created_by", sa.String(length=100), nullable=True),
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.text("now()"),
            nullable=False,
            comment="创建时间",
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            server_default=sa.text("now()"),
            nullable=False,
            comment="更新时间",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
    )


def downgrade() -> None:
    """删除本迁移创建的数据源表。"""
    op.drop_table("tool_datasources")
