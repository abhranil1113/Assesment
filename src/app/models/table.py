from typing import TYPE_CHECKING
from sqlalchemy import CheckConstraint, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.models.booking import Booking


class RestaurantTable(Base):
    """Physical table inside a single restaurant's schema."""

    __tablename__ = "tables"
    __table_args__ = (
        UniqueConstraint("table_number", name="table_number"),
        CheckConstraint("capacity > 0", name="capacity_positive"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    table_number: Mapped[str] = mapped_column(String(20), nullable=False)
    capacity: Mapped[int] = mapped_column(Integer, nullable=False)

    bookings: Mapped[list["Booking"]] = relationship(
        back_populates="table", cascade="all, delete-orphan"
    )
