from datetime import datetime
from sqlalchemy import Boolean, DateTime, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class Tenant(Base):
    """Maps a fixed bearer token to a restaurant's isolated PostgreSQL schema."""

    __tablename__ = "tenants"
    __table_args__ = (
        UniqueConstraint("schema_name", name="schema_name"),
        UniqueConstraint("api_token", name="api_token"),
        {"schema": "public"},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    schema_name: Mapped[str] = mapped_column(String(63), nullable=False)
    api_token: Mapped[str] = mapped_column(String(128), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
