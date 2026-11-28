from sqlalchemy import String, Text, Integer, JSON, Numeric, BigInteger, Boolean, Index
from sqlalchemy.orm import Mapped, mapped_column
from src.core.base_model import BaseModel


class Tool(BaseModel):
    """工具表"""
    __tablename__ = "tools"

    name: Mapped[str] = mapped_column(String(200), unique=True, comment="工具名称")
    description: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="工具描述"
    )
    type: Mapped[str] = mapped_column(
        String(50), comment="工具类型: builtin/http_api"
    )
    status: Mapped[str] = mapped_column(
        String(50), default="disabled", comment="状态: enabled/disabled/error"
    )
    config: Mapped[dict | None] = mapped_column(
        JSON, nullable=True, comment="工具配置（因类型而异）"
    )
    function_definition: Mapped[dict | None] = mapped_column(
        JSON, nullable=True,
        comment="Function Calling 定义（OpenAI 格式）"
    )
    call_count_7d: Mapped[int] = mapped_column(
        Integer, default=0, comment="近7天调用次数（兼容旧字段，读取时由日志聚合）"
    )
    success_rate: Mapped[float] = mapped_column(
        Numeric(5, 2), default=0, comment="成功率 %（兼容旧字段，读取时由日志聚合）"
    )
    avg_latency: Mapped[int] = mapped_column(
        Integer, default=0, comment="平均延迟 ms（兼容旧字段，读取时由日志聚合）"
    )
    created_by: Mapped[str | None] = mapped_column(
        String(100), nullable=True, comment="创建者"
    )


class ToolCallLog(BaseModel):
    """工具执行记录，为工具调用统计提供数据源。"""
    __tablename__ = "tool_call_logs"
    __table_args__ = (Index("ix_tool_call_logs_tool_created_at", "tool_id", "created_at"),)

    tool_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    tool_name: Mapped[str] = mapped_column(String(200), nullable=False)
    source: Mapped[str] = mapped_column(String(30), nullable=False)
    agent_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    conversation_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    message_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    arguments: Mapped[dict] = mapped_column(JSON, nullable=False)
    output: Mapped[str] = mapped_column(Text, nullable=False)
    success: Mapped[bool] = mapped_column(Boolean, nullable=False)
    error_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False)
