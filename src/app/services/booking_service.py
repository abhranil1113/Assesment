from datetime import date, datetime, time, timedelta, timezone
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.database.session import get_tenant_session
from app.models.booking import Booking
from app.models.table import RestaurantTable

BOOKING_DURATION = timedelta(hours=2)


def _to_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _serialize_booking(b: Booking) -> dict:
    return {
        "id": b.id,
        "table_id": b.table_id,
        "guest_name": b.guest_name,
        "party_size": b.party_size,
        "starts_at": b.starts_at.isoformat(),
        "ends_at": b.ends_at.isoformat(),
        "status": b.status,
    }


def list_bookings(schema_name: str, target_date: date) -> list[dict]:
    """List all bookings for the tenant on the given UTC date."""
    day_start = datetime.combine(target_date, time.min, tzinfo=timezone.utc)
    day_end = day_start + timedelta(days=1)

    with get_tenant_session(schema_name) as session:
        rows = (
            session.execute(
                select(Booking)
                .where(Booking.starts_at >= day_start, Booking.starts_at < day_end)
                .order_by(Booking.starts_at.asc(), Booking.id.asc())
            )
            .scalars()
            .all()
        )
        return [_serialize_booking(b) for b in rows]


def create_booking(
    schema_name: str,
    table_id: int,
    guest_name: str,
    party_size: int,
    starts_at: datetime,
) -> dict:
    """Create a 2-hour booking, relying on PostgreSQL EXCLUDE constraint for concurrency."""
    if not guest_name or not guest_name.strip():
        raise ValueError("guest_name must not be empty")
    if party_size <= 0:
        raise ValueError("party_size must be greater than 0")

    start_utc = _to_utc(starts_at)
    end_utc = start_utc + BOOKING_DURATION

    with get_tenant_session(schema_name) as session:
        table = session.execute(
            select(RestaurantTable).where(RestaurantTable.id == table_id)
        ).scalar_one_or_none()

        if table is None:
            raise ValueError(f"Table {table_id} does not exist")
        if party_size > table.capacity:
            raise ValueError(
                f"party_size ({party_size}) exceeds table capacity ({table.capacity})"
            )

        booking = Booking(
            table_id=table_id,
            guest_name=guest_name.strip(),
            party_size=party_size,
            starts_at=start_utc,
            ends_at=end_utc,
            status="confirmed",
        )
        session.add(booking)
        try:
            session.flush()
        except IntegrityError as exc:
            pgcode = getattr(exc.orig, "pgcode", None)
            if pgcode == "23P01" or "excl_bookings_no_overlap" in str(exc.orig):
                raise ValueError(
                    "Time slot overlaps with an existing confirmed booking"
                ) from exc
            raise ValueError(f"Booking constraint violation: {exc.orig}") from exc

        return _serialize_booking(booking)


def cancel_booking(schema_name: str, booking_id: int) -> dict:
    """Cancel an existing booking belonging to the tenant."""
    with get_tenant_session(schema_name) as session:
        booking = session.execute(
            select(Booking).where(Booking.id == booking_id)
        ).scalar_one_or_none()

        if booking is None:
            raise ValueError(f"Booking {booking_id} not found")
        if booking.status == "cancelled":
            raise ValueError(f"Booking {booking_id} is already cancelled")

        booking.status = "cancelled"
        session.flush()
        return _serialize_booking(booking)
