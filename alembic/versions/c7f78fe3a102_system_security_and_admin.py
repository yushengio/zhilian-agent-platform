"""system security, API keys, audit, alerts and settings

Revision ID: c7f78fe3a102
Revises: a9e4d9176b21
Create Date: 2026-11-28
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "c7f78fe3a102"
down_revision: Union[str, Sequence[str], None] = "a9e4d9176b21"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("password_version", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("conversations", sa.Column("api_key_id", sa.BigInteger(), nullable=True))
    op.create_table("api_keys",
        sa.Column("name",sa.String(200),nullable=False),sa.Column("key_prefix",sa.String(20),nullable=False),
        sa.Column("key_hash",sa.String(64),nullable=False),sa.Column("agent_ids",sa.JSON(),nullable=False),
        sa.Column("rate_limit_per_minute",sa.Integer(),server_default="60",nullable=False),sa.Column("status",sa.String(20),server_default="active",nullable=False),
        sa.Column("expires_at",sa.DateTime(),nullable=True),sa.Column("last_used_at",sa.DateTime(),nullable=True),
        sa.Column("usage_count",sa.BigInteger(),server_default="0",nullable=False),sa.Column("created_by",sa.BigInteger(),nullable=False),
        sa.Column("id",sa.BigInteger(),primary_key=True,autoincrement=True),sa.Column("created_at",sa.DateTime(),server_default=sa.text("now()"),nullable=False),
        sa.Column("updated_at",sa.DateTime(),server_default=sa.text("now()"),nullable=False),
        sa.ForeignKeyConstraint(["created_by"],["users.id"],ondelete="CASCADE"),sa.UniqueConstraint("key_hash"))
    # MySQL requires the referenced table to exist before adding this FK.
    op.create_foreign_key("fk_conversations_api_key_id_api_keys", "conversations", "api_keys", ["api_key_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_api_keys_status","api_keys",["status"])
    op.create_index("ix_conversations_api_key_id","conversations",["api_key_id"])
    op.create_table("audit_logs",
        sa.Column("user_id",sa.BigInteger(),nullable=True),sa.Column("username",sa.String(100),nullable=True),sa.Column("action",sa.String(30),nullable=False),
        sa.Column("module",sa.String(30),nullable=False),sa.Column("resource_id",sa.String(100),nullable=True),sa.Column("resource_name",sa.String(200),nullable=True),
        sa.Column("detail",sa.JSON(),nullable=True),sa.Column("ip_address",sa.String(45),nullable=True),sa.Column("user_agent",sa.String(500),nullable=True),
        sa.Column("status",sa.String(20),server_default="success",nullable=False),sa.Column("error_message",sa.Text(),nullable=True),
        sa.Column("id",sa.BigInteger(),primary_key=True,autoincrement=True),sa.Column("created_at",sa.DateTime(),server_default=sa.text("now()"),nullable=False),
        sa.Column("updated_at",sa.DateTime(),server_default=sa.text("now()"),nullable=False),sa.ForeignKeyConstraint(["user_id"],["users.id"],ondelete="SET NULL"))
    op.create_index("ix_audit_logs_created_at","audit_logs",["created_at"]);op.create_index("ix_audit_logs_module_action","audit_logs",["module","action"]);op.create_index("ix_audit_logs_user_id","audit_logs",["user_id"])
    op.create_table("alert_rules",
        sa.Column("name",sa.String(200),nullable=False),sa.Column("metric",sa.String(40),nullable=False),sa.Column("scope_agent_id",sa.BigInteger(),nullable=True),
        sa.Column("operator",sa.String(10),nullable=False),sa.Column("threshold",sa.Numeric(14,4),nullable=False),sa.Column("window_minutes",sa.Integer(),server_default="30",nullable=False),
        sa.Column("min_samples",sa.Integer(),server_default="10",nullable=False),sa.Column("severity",sa.String(20),server_default="warning",nullable=False),
        sa.Column("enabled",sa.Boolean(),server_default=sa.text("1"),nullable=False),sa.Column("cooldown_minutes",sa.Integer(),server_default="60",nullable=False),
        sa.Column("id",sa.BigInteger(),primary_key=True,autoincrement=True),sa.Column("created_at",sa.DateTime(),server_default=sa.text("now()"),nullable=False),
        sa.Column("updated_at",sa.DateTime(),server_default=sa.text("now()"),nullable=False),sa.ForeignKeyConstraint(["scope_agent_id"],["agents.id"],ondelete="CASCADE"))
    op.create_index("ix_alert_rules_enabled","alert_rules",["enabled"])
    op.create_table("alert_events",
        sa.Column("rule_id",sa.BigInteger(),nullable=True),sa.Column("rule_name",sa.String(200),nullable=False),sa.Column("severity",sa.String(20),nullable=False),
        sa.Column("metric_value",sa.Numeric(14,4),nullable=False),sa.Column("threshold",sa.Numeric(14,4),nullable=False),sa.Column("message",sa.Text(),nullable=False),
        sa.Column("status",sa.String(20),server_default="firing",nullable=False),sa.Column("acknowledged_by",sa.BigInteger(),nullable=True),
        sa.Column("acknowledged_at",sa.DateTime(),nullable=True),sa.Column("resolved_at",sa.DateTime(),nullable=True),
        sa.Column("id",sa.BigInteger(),primary_key=True,autoincrement=True),sa.Column("created_at",sa.DateTime(),server_default=sa.text("now()"),nullable=False),
        sa.Column("updated_at",sa.DateTime(),server_default=sa.text("now()"),nullable=False),sa.ForeignKeyConstraint(["rule_id"],["alert_rules.id"],ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["acknowledged_by"],["users.id"],ondelete="SET NULL"))
    op.create_index("ix_alert_events_status_created_at","alert_events",["status","created_at"])
    op.create_table("system_settings",sa.Column("key",sa.String(100),nullable=False),sa.Column("value",sa.JSON(),nullable=False),sa.Column("updated_by",sa.BigInteger(),nullable=True),
        sa.Column("id",sa.BigInteger(),primary_key=True,autoincrement=True),sa.Column("created_at",sa.DateTime(),server_default=sa.text("now()"),nullable=False),
        sa.Column("updated_at",sa.DateTime(),server_default=sa.text("now()"),nullable=False),sa.UniqueConstraint("key"))


def downgrade() -> None:
    op.drop_table("system_settings")
    op.drop_index("ix_alert_events_status_created_at",table_name="alert_events");op.drop_table("alert_events")
    op.drop_index("ix_alert_rules_enabled",table_name="alert_rules");op.drop_table("alert_rules")
    op.drop_index("ix_audit_logs_user_id",table_name="audit_logs");op.drop_index("ix_audit_logs_module_action",table_name="audit_logs");op.drop_index("ix_audit_logs_created_at",table_name="audit_logs");op.drop_table("audit_logs")
    op.drop_index("ix_api_keys_status",table_name="api_keys");op.drop_table("api_keys")
    op.drop_index("ix_conversations_api_key_id",table_name="conversations");op.drop_constraint("fk_conversations_api_key_id_api_keys","conversations",type_="foreignkey");op.drop_column("conversations","api_key_id")
    op.drop_column("users","password_version")
