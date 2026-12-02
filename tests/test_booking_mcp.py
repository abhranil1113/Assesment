from concurrent.futures import ThreadPoolExecutor
import uuid

import pytest
from sqlalchemy import text

from app.database.session import engine, get_public_session
from app.main import cancel_booking, create_booking, list_bookings
from app.models.tenant import Tenant
from app.services.tenant_service import provision_tenant, resolve_tenant


def test_create_list_and_cancel_booking(isolated_tenants, monkeypatch):
    token_a = isolated_tenants["a"].api_token
    monkeypatch.setenv("TABLETAP_TOKEN", token_a)

    created = create_booking(
        table_id=1,
        guest_name="Alice",
        party_size=2,
        starts_at="2026-12-10T18:00:00+00:00",
    )
    assert created["guest_name"] == "Alice"
    assert created["status"] == "confirmed"
    assert created["starts_at"] == "2026-12-10T18:00:00+00:00"
    assert created["ends_at"] == "2026-12-10T20:00:00+00:00"

    listed = list_bookings(date="2026-12-10")
    assert len(listed) == 1
    assert listed[0]["id"] == created["id"]

    cancelled = cancel_booking(booking_id=created["id"])
    assert cancelled["status"] == "cancelled"


def test_invalid_token_rejected(isolated_tenants, monkeypatch):
    monkeypatch.setenv("TABLETAP_TOKEN", "invalid_token_xyz")
    with pytest.raises(PermissionError, match="Invalid or inactive API token"):
        list_bookings(date="2026-12-10")


def test_cross_tenant_isolation(isolated_tenants, monkeypatch):
    token_a = isolated_tenants["a"].api_token
    token_b = isolated_tenants["b"].api_token

    monkeypatch.setenv("TABLETAP_TOKEN", token_a)
    booking_a = create_booking(
        table_id=1,
        guest_name="Alice",
        party_size=2,
        starts_at="2026-12-11T18:00:00+00:00",
    )

    monkeypatch.setenv("TABLETAP_TOKEN", token_b)
    assert list_bookings(date="2026-12-11") == []
    with pytest.raises(ValueError, match="not found"):
        cancel_booking(booking_id=booking_a["id"])


def test_invalid_party_size_and_table_id(isolated_tenants, monkeypatch):
    monkeypatch.setenv("TABLETAP_TOKEN", isolated_tenants["a"].api_token)

    with pytest.raises(ValueError, match="greater than 0"):
        create_booking(1, "Bob", 0, "2026-12-12T18:00:00+00:00")

    with pytest.raises(ValueError, match="exceeds table capacity"):
        create_booking(1, "Bob", 10, "2026-12-12T18:00:00+00:00")

    with pytest.raises(ValueError, match="does not exist"):
        create_booking(999, "Bob", 2, "2026-12-12T18:00:00+00:00")


def test_overlapping_booking_rejected_and_back_to_back_allowed(
    isolated_tenants, monkeypatch
):
    monkeypatch.setenv("TABLETAP_TOKEN", isolated_tenants["a"].api_token)

    create_booking(1, "Guest 1", 2, "2026-12-13T18:00:00+00:00")

    # Overlaps [18:00, 20:00)
    with pytest.raises(ValueError, match="overlaps"):
        create_booking(1, "Guest 2", 2, "2026-12-13T19:00:00+00:00")

    # Back-to-back [20:00, 22:00) is allowed
    next_slot = create_booking(1, "Guest 3", 2, "2026-12-13T20:00:00+00:00")
    assert next_slot["status"] == "confirmed"


def test_concurrent_bookings_no_double_booking(isolated_tenants, monkeypatch):
    monkeypatch.setenv("TABLETAP_TOKEN", isolated_tenants["a"].api_token)

    def attempt(i: int):
        return create_booking(
            table_id=1,
            guest_name=f"Concurrent Guest {i}",
            party_size=2,
            starts_at="2026-12-14T18:00:00+00:00",
        )

    results = []
    errors = []
    with ThreadPoolExecutor(max_workers=5) as pool:
        futures = [pool.submit(attempt, i) for i in range(5)]
        for fut in futures:
            try:
                results.append(fut.result())
            except ValueError as exc:
                errors.append(str(exc))

    assert len(results) == 1
    assert len(errors) == 4


def test_dynamic_tenant_registration_without_restart(monkeypatch):
    suffix = uuid.uuid4().hex[:8]
    schema_c = f"test_gamma_{suffix}"
    token_c = f"tok_gamma_{suffix}"

    try:
        provision_tenant(
            name="Gamma Grill",
            schema_name=schema_c,
            api_token=token_c,
            initial_tables=[("T1", 4)],
        )
        resolved = resolve_tenant(token_c)
        assert resolved.schema_name == schema_c

        monkeypatch.setenv("TABLETAP_TOKEN", token_c)
        booking = create_booking(1, "New Tenant Guest", 2, "2026-12-15T18:00:00+00:00")
        assert booking["status"] == "confirmed"
    finally:
        with engine.begin() as conn:
            conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema_c}" CASCADE'))
        with get_public_session() as session:
            session.query(Tenant).filter(Tenant.schema_name == schema_c).delete()
