import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import threading
import uuid

import pytest
from mcp.server.mcpserver.exceptions import ToolError
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, ProgrammingError

from app.database.session import engine, get_public_session, get_tenant_session
from app.main import cancel_booking, create_booking, list_bookings, mcp
from app.models.tenant import Tenant
from app.services.tenant_service import provision_tenant, resolve_tenant


def test_mcp_tool_registration_and_call_tool(isolated_tenants, monkeypatch):
    tools = asyncio.run(mcp.list_tools())
    assert [t.name for t in tools] == [
        "list_bookings",
        "create_booking",
        "cancel_booking",
    ]
    for tool in tools:
        assert "ctx" not in tool.input_schema.get("properties", {})

    monkeypatch.setenv("TABLETAP_TOKEN", isolated_tenants["a"].api_token)
    res = asyncio.run(
        mcp.call_tool(
            "create_booking",
            {
                "table_id": 1,
                "guest_name": "MCP Caller",
                "party_size": 2,
                "starts_at": "2026-12-09T18:00:00+00:00",
            },
        )
    )
    assert not res.is_error


def test_create_booking_and_two_hour_duration(isolated_tenants, monkeypatch):
    monkeypatch.setenv("TABLETAP_TOKEN", isolated_tenants["a"].api_token)

    created = create_booking(
        table_id=1,
        guest_name="Alice",
        party_size=2,
        starts_at="2026-12-10T18:00:00+00:00",
    )
    assert created["guest_name"] == "Alice"
    assert created["party_size"] == 2
    assert created["status"] == "confirmed"

    start = datetime.fromisoformat(created["starts_at"])
    end = datetime.fromisoformat(created["ends_at"])
    assert (end - start).total_seconds() == 7200


def test_list_bookings_by_date(isolated_tenants, monkeypatch):
    monkeypatch.setenv("TABLETAP_TOKEN", isolated_tenants["a"].api_token)

    create_booking(1, "Day One", 2, "2026-12-10T18:00:00+00:00")
    create_booking(1, "Day Two", 2, "2026-12-11T18:00:00+00:00")

    day_one = list_bookings(date="2026-12-10")
    assert len(day_one) == 1
    assert day_one[0]["guest_name"] == "Day One"


def test_cancel_booking_and_repeat_rejection(isolated_tenants, monkeypatch):
    monkeypatch.setenv("TABLETAP_TOKEN", isolated_tenants["a"].api_token)

    created = create_booking(1, "Alice", 2, "2026-12-10T18:00:00+00:00")
    cancelled = cancel_booking(booking_id=created["id"])
    assert cancelled["status"] == "cancelled"

    with pytest.raises(ToolError, match="already cancelled"):
        cancel_booking(booking_id=created["id"])

    with pytest.raises(ToolError, match="not found"):
        cancel_booking(booking_id=999999)


def test_invalid_token_rejected(isolated_tenants, monkeypatch):
    monkeypatch.setenv("TABLETAP_TOKEN", "invalid_token_xyz")
    with pytest.raises(ToolError, match="Invalid or inactive API token"):
        list_bookings(date="2026-12-10")

    monkeypatch.setenv("TABLETAP_TOKEN", "")
    with pytest.raises(ToolError, match="Missing API token"):
        list_bookings(date="2026-12-10")


def test_inactive_tenant_rejected(isolated_tenants, monkeypatch):
    token_a = isolated_tenants["a"].api_token
    with get_public_session() as session:
        tenant = session.query(Tenant).filter(Tenant.api_token == token_a).one()
        tenant.is_active = False

    monkeypatch.setenv("TABLETAP_TOKEN", token_a)
    with pytest.raises(ToolError, match="Invalid or inactive API token"):
        list_bookings(date="2026-12-10")


def test_cross_tenant_booking_and_table_isolation(isolated_tenants, monkeypatch):
    token_a = isolated_tenants["a"].api_token
    token_b = isolated_tenants["b"].api_token
    schema_b = isolated_tenants["b"].schema_name

    # Tenant A has T1 (id=1) and T2 (id=2); Tenant B only has T1 (id=1)
    monkeypatch.setenv("TABLETAP_TOKEN", token_a)
    booking_a = create_booking(2, "Alice", 2, "2026-12-11T18:00:00+00:00")

    monkeypatch.setenv("TABLETAP_TOKEN", token_b)
    assert list_bookings(date="2026-12-11") == []

    # Tenant B cannot cancel Tenant A's booking
    with pytest.raises(ToolError, match="not found"):
        cancel_booking(booking_id=booking_a["id"])

    # Tenant B cannot see Tenant A's table id=2
    with pytest.raises(ToolError, match="does not exist"):
        create_booking(2, "Bob", 2, "2026-12-11T18:00:00+00:00")

    # Tenant session search_path excludes public.tenants
    with pytest.raises(ProgrammingError):
        with get_tenant_session(schema_b) as session:
            session.execute(text("SELECT COUNT(*) FROM tenants")).scalar()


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

    # Overlaps [18:00, 20:00)
    with pytest.raises(ToolError, match="overlaps"):
        create_booking(1, "Guest 2", 2, "2026-12-13T19:00:00+00:00")

    # Back-to-back [20:00, 22:00) is allowed
    next_slot = create_booking(1, "Guest 3", 2, "2026-12-13T20:00:00+00:00")
    assert next_slot["status"] == "confirmed"

    # Cancelling the first booking frees [18:00, 20:00) for a new booking
    cancel_booking(first["id"])
    rebooked = create_booking(1, "Guest 4", 2, "2026-12-13T18:00:00+00:00")
    assert rebooked["status"] == "confirmed"


def test_concurrent_bookings_no_double_booking(isolated_tenants, monkeypatch):
    monkeypatch.setenv("TABLETAP_TOKEN", isolated_tenants["a"].api_token)
    barrier = threading.Barrier(5)

    def attempt(i: int):
        barrier.wait()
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
            except ToolError as exc:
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


def test_provisioning_failure_rolls_back_atomically():
    suffix = uuid.uuid4().hex[:8]
    schema_fail = f"test_fail_{suffix}"
    token_fail = f"tok_fail_{suffix}"

    # Invalid table capacity (0) violates CheckConstraint("capacity > 0")
    with pytest.raises(IntegrityError):
        provision_tenant(
            name="Broken Bistro",
            schema_name=schema_fail,
            api_token=token_fail,
            initial_tables=[("T1", 0)],
        )

    # Verify neither a Tenant row nor a partial PostgreSQL schema remains
    with get_public_session() as session:
        row = (
            session.query(Tenant)
            .filter(Tenant.schema_name == schema_fail)
            .one_or_none()
        )
        assert row is None

    with engine.connect() as conn:
        schema_exists = conn.execute(
            text(
                "SELECT schema_name FROM information_schema.schemata WHERE schema_name = :s"
            ),
            {"s": schema_fail},
        ).scalar_one_or_none()
        assert schema_exists is None
