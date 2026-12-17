from sqlalchemy import Integer, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from src.core.base_model import BaseModel


class ToolDatasource(BaseModel):
    __tablename__ = "tool_datasources"
    name: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    host: Mapped[str] = mapped_column(String(253), nullable=False)
    port: Mapped[int] = mapped_column(
        Integer, nullable=False, default=3306, server_default="3306"
    )
    database: Mapped[str] = mapped_column(String(64), nullable=False)
    username: Mapped[str] = mapped_column(String(100), nullable=False)
    password: Mapped[str] = mapped_column(
        Text, nullable=False, default="", server_default=text("('')")
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="enabled", server_default="enabled"
    )
    created_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
