from datetime import datetime
from typing import TYPE_CHECKING
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, func, text
from sqlalchemy.dialects.postgresql import ExcludeConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.models.table import RestaurantTable


class Booking(Base):
    """A 2-hour table reservation inside a single restaurant's schema."""

    __tablename__ = "bookings"
    __table_args__ = (
        CheckConstraint("party_size > 0", name="party_size_positive"),
        CheckConstraint("ends_at > starts_at", name="ends_after_starts"),
        CheckConstraint(
            "status IN ('confirmed', 'cancelled')", name="valid_status"
        ),
        ExcludeConstraint(
            ("table_id", "="),
            (text("tstzrange(starts_at, ends_at, '[)')"), "&&"),
            name="excl_bookings_no_overlap",
            using="gist",
            where=text("status = 'confirmed'"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    table_id: Mapped[int] = mapped_column(
        ForeignKey("tables.id", ondelete="RESTRICT"), nullable=False
    )
    guest_name: Mapped[str] = mapped_column(String(120), nullable=False)
    party_size: Mapped[int] = mapped_column(Integer, nullable=False)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), server_default="confirmed", nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    table: Mapped["RestaurantTable"] = relationship(back_populates="bookings")
