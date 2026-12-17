"""conversation variables

Revision ID: f111a01b2026
Revises: e106c8d92a41
Create Date: 2026-12-10 23:42:42.869054

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# 新迁移：不改写历史 revision。
revision: str = "f111a01b2026"
down_revision: Union[str, Sequence[str], None] = "e106c8d92a41"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """为既有会话添加可空变量值。"""
    op.add_column("conversations", sa.Column("variables", sa.JSON(), nullable=True))


def downgrade() -> None:
    """降级会移除变量列及其值。"""
    op.drop_column("conversations", "variables")
