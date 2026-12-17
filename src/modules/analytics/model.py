from datetime import date
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Date,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from src.core.base_model import BaseModel


class UsageDailyStat(BaseModel):
    __tablename__ = "usage_daily_stats"
    __table_args__ = (
        UniqueConstraint(
            "stat_date",
            "source",
            "kind",
            "agent_id",
            "model_id",
            "user_id",
            "currency",
            name="uq_usage_daily_dimensions",
        ),
        Index("ix_usage_daily_stat_date", "stat_date"),
    )

    stat_date: Mapped[date] = mapped_column(Date, nullable=False)
    source: Mapped[str] = mapped_column(String(30), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    agent_id: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    model_id: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    model_name: Mapped[str] = mapped_column(String(100), nullable=False)
    currency: Mapped[str] = mapped_column(
        String(10), nullable=False, default="UNKNOWN", server_default="UNKNOWN"
    )
    call_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    success_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    prompt_tokens: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    completion_tokens: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0
    )
    total_tokens: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    cost: Mapped[Decimal] = mapped_column(
        Numeric(14, 6), nullable=False, default=Decimal("0")
    )
    latency_ms_sum: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    first_token_ms_sum: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0
    )
    first_token_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
