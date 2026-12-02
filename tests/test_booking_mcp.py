from datetime import datetime

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from app.main import cancel_booking, create_booking, list_bookings


def test_create_booking_and_two_hour_duration(isolated_tenants, monkeypatch):
    monkeypatch.setenv("TABLETAP_TOKEN", isolated_tenants["a"].api_token)

    created = create_booking(
        table_id=1,
        guest_name="Alice",
        party_size=2,
        starts_at="2026-12-10T18:00:00Z",
    )
    assert created["guest_name"] == "Alice"
    assert created["party_size"] == 2
    assert created["status"] == "confirmed"
    assert created["starts_at"] == "2026-12-10T18:00:00+00:00"
    assert created["ends_at"] == "2026-12-10T20:00:00+00:00"

    start = datetime.fromisoformat(created["starts_at"])
    end = datetime.fromisoformat(created["ends_at"])
    assert (end - start).total_seconds() == 7200


def test_list_bookings_by_date_and_utc_normalization(isolated_tenants, monkeypatch):
    monkeypatch.setenv("TABLETAP_TOKEN", isolated_tenants["a"].api_token)

    # 2026-12-11T01:00:00+05:30 == 2026-12-10T19:30:00+00:00 (UTC Dec 10)
    create_booking(1, "Late UTC", 2, "2026-12-11T01:00:00+05:30")
    create_booking(1, "Next Day", 2, "2026-12-11T18:00:00+00:00")

    dec_10 = list_bookings(date="2026-12-10")
    assert len(dec_10) == 1
    assert dec_10[0]["guest_name"] == "Late UTC"


def test_invalid_date_and_timestamp_formats(isolated_tenants, monkeypatch):
    monkeypatch.setenv("TABLETAP_TOKEN", isolated_tenants["a"].api_token)

    with pytest.raises(ToolError, match="YYYY-MM-DD"):
        list_bookings(date="12-10-2026")

    with pytest.raises(ToolError, match="ISO-8601"):
        create_booking(1, "Bob", 2, "not-a-timestamp")


def test_cancel_booking_and_repeat_rejection(isolated_tenants, monkeypatch):
    monkeypatch.setenv("TABLETAP_TOKEN", isolated_tenants["a"].api_token)

    created = create_booking(1, "Alice", 2, "2026-12-10T18:00:00+00:00")
    cancelled = cancel_booking(booking_id=created["id"])
    assert cancelled["status"] == "cancelled"

    with pytest.raises(ToolError, match="already cancelled"):
        cancel_booking(booking_id=created["id"])

    with pytest.raises(ToolError, match="not found"):
        cancel_booking(booking_id=999999)


def test_invalid_booking_inputs(isolated_tenants, monkeypatch):
    monkeypatch.setenv("TABLETAP_TOKEN", isolated_tenants["a"].api_token)

    with pytest.raises(ToolError, match="guest_name must not be empty"):
        create_booking(1, "   ", 2, "2026-12-12T18:00:00+00:00")

    with pytest.raises(ToolError, match="greater than 0"):
        create_booking(1, "Bob", 0, "2026-12-12T18:00:00+00:00")

    with pytest.raises(ToolError, match="exceeds table capacity"):
        create_booking(1, "Bob", 10, "2026-12-12T18:00:00+00:00")

    with pytest.raises(ToolError, match="does not exist"):
        create_booking(999, "Bob", 2, "2026-12-12T18:00:00+00:00")


def test_overlapping_rejected_and_rebook_after_cancel_allowed(
    isolated_tenants, monkeypatch
):
    monkeypatch.setenv("TABLETAP_TOKEN", isolated_tenants["a"].api_token)

    first = create_booking(1, "Guest 1", 2, "2026-12-13T18:00:00+00:00")

    with pytest.raises(ToolError, match="overlaps"):
        create_booking(1, "Guest 2", 2, "2026-12-13T19:00:00+00:00")

    # Back-to-back [20:00, 22:00) is allowed
    next_slot = create_booking(1, "Guest 3", 2, "2026-12-13T20:00:00+00:00")
    assert next_slot["status"] == "confirmed"

    # Cancelling the first booking frees [18:00, 20:00)
    cancel_booking(first["id"])
    rebooked = create_booking(1, "Guest 4", 2, "2026-12-13T18:00:00+00:00")
    assert rebooked["status"] == "confirmed"
