from concurrent.futures import ThreadPoolExecutor
import threading
import uuid

import pytest
from mcp.server.mcpserver.exceptions import ToolError
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.database.session import engine, get_public_session
from app.main import cancel_booking, create_booking
from app.models.tenant import Tenant
from app.services.tenant_service import provision_tenant, resolve_tenant


def _cleanup_schema(schema_name: str) -> None:
    with engine.begin() as conn:
        conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema_name}" CASCADE'))
    with get_public_session() as session:
        session.query(Tenant).filter(Tenant.schema_name == schema_name).delete()


def test_concurrent_bookings_same_table_only_one_succeeds(isolated_tenants, monkeypatch):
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

    results, errors = [], []
    with ThreadPoolExecutor(max_workers=5) as pool:
        futures = [pool.submit(attempt, i) for i in range(5)]
        for fut in futures:
            try:
                results.append(fut.result())
            except ToolError as exc:
                errors.append(str(exc))

    assert len(results) == 1
    assert len(errors) == 4


def test_concurrent_bookings_different_tables_both_succeed(isolated_tenants, monkeypatch):
    monkeypatch.setenv("TABLETAP_TOKEN", isolated_tenants["a"].api_token)
    barrier = threading.Barrier(2)

    def book_table(tid: int):
        barrier.wait()
        return create_booking(
            table_id=tid,
            guest_name=f"Table {tid} Guest",
            party_size=2,
            starts_at="2026-12-14T21:00:00+00:00",
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(book_table, 1)
        f2 = pool.submit(book_table, 2)
        b1 = f1.result()
        b2 = f2.result()

    assert b1["status"] == "confirmed"
    assert b2["status"] == "confirmed"


def test_tenant_schema_has_gist_exclusion_constraint(isolated_tenants):
    schema_a = isolated_tenants["a"].schema_name
    with engine.connect() as conn:
        con_def = conn.execute(
            text(
                "SELECT pg_get_constraintdef(c.oid) "
                "FROM pg_constraint c "
                "JOIN pg_namespace n ON n.oid = c.connamespace "
                "WHERE n.nspname = :s AND c.conname = 'excl_bookings_no_overlap'"
            ),
            {"s": schema_a},
        ).scalar_one_or_none()
    assert con_def is not None
    assert "EXCLUDE USING gist" in con_def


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
        cancelled = cancel_booking(booking["id"])
        assert cancelled["status"] == "cancelled"
    finally:
        _cleanup_schema(schema_c)


def test_duplicate_schema_and_token_rejected_cleanly(isolated_tenants):
    existing = isolated_tenants["a"]

    # Duplicate schema name fails without harming existing tenant
    with pytest.raises(IntegrityError):
        provision_tenant("Dup Schema", existing.schema_name, f"tok_new_{uuid.uuid4().hex[:6]}")
    assert resolve_tenant(existing.api_token).schema_name == existing.schema_name

    # Duplicate token fails and does not leave a dangling schema
    new_schema = f"test_duptok_{uuid.uuid4().hex[:8]}"
    try:
        with pytest.raises(IntegrityError):
            provision_tenant("Dup Token", new_schema, existing.api_token)
        with engine.connect() as conn:
            exists = conn.execute(
                text("SELECT schema_name FROM information_schema.schemata WHERE schema_name = :s"),
                {"s": new_schema},
            ).scalar_one_or_none()
        assert exists is None
    finally:
        _cleanup_schema(new_schema)


def test_concurrent_provisioning_same_schema_only_one_succeeds():
    suffix = uuid.uuid4().hex[:8]
    schema_name = f"test_race_{suffix}"
    barrier = threading.Barrier(2)

    def attempt(idx: int):
        barrier.wait()
        return provision_tenant(
            name=f"Race {idx}",
            schema_name=schema_name,
            api_token=f"tok_race_{idx}_{suffix}",
            initial_tables=[("T1", 4)],
        )

    successes, failures = [], []
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(attempt, i) for i in range(2)]
            for fut in futures:
                try:
                    successes.append(fut.result())
                except IntegrityError as exc:
                    failures.append(exc)
        assert len(successes) == 1
        assert len(failures) == 1
    finally:
        _cleanup_schema(schema_name)


def test_provisioning_failure_rolls_back_atomically():
    suffix = uuid.uuid4().hex[:8]
    schema_fail = f"test_fail_{suffix}"
    token_fail = f"tok_fail_{suffix}"

    with pytest.raises(IntegrityError):
        provision_tenant(
            name="Broken Bistro",
            schema_name=schema_fail,
            api_token=token_fail,
            initial_tables=[("T1", 0)],
        )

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
