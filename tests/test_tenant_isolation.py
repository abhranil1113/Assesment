import pytest
from mcp.server.mcpserver.exceptions import ToolError
from sqlalchemy import create_engine, text
from sqlalchemy.exc import ProgrammingError

from app.config.settings import settings
from app.database.session import get_public_session, get_tenant_session, validate_schema_name
from app.main import cancel_booking, create_booking, list_bookings
from app.models.tenant import Tenant


@pytest.mark.parametrize(
    "bad_schema",
    [
        "public",
        "information_schema",
        "pg_catalog",
        "pg_temp_1",
        "BadSchema",
        "123abc",
        "a; DROP SCHEMA public;",
        "a",
    ],
)
def test_schema_validation_rejects_reserved_and_unsafe_names(bad_schema):
    with pytest.raises(ValueError, match="Invalid tenant schema name"):
        validate_schema_name(bad_schema)

    with pytest.raises(ValueError, match="Invalid tenant schema name"):
        with get_tenant_session(bad_schema):
            pass


def test_invalid_missing_and_inactive_tokens_rejected(isolated_tenants, monkeypatch):
    monkeypatch.setenv("TABLETAP_TOKEN", "invalid_token_xyz")
    with pytest.raises(ToolError, match="Invalid or inactive API token"):
        list_bookings(date="2026-12-10")

    monkeypatch.setenv("TABLETAP_TOKEN", "")
    with pytest.raises(ToolError, match="Missing API token"):
        list_bookings(date="2026-12-10")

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

    with pytest.raises(ToolError, match="not found"):
        cancel_booking(booking_id=booking_a["id"])

    with pytest.raises(ToolError, match="does not exist"):
        create_booking(2, "Bob", 2, "2026-12-11T18:00:00+00:00")

    # Tenant session search_path excludes public.tenants
    with pytest.raises(ProgrammingError):
        with get_tenant_session(schema_b) as session:
            session.execute(text("SELECT COUNT(*) FROM tenants")).scalar()


def test_pooled_connection_does_not_leak_search_path(isolated_tenants):
    schema_a = isolated_tenants["a"].schema_name
    single_conn_engine = create_engine(settings.DATABASE_URL, pool_size=1, max_overflow=0)
    try:
        with single_conn_engine.connect() as conn:
            with conn.begin():
                conn.execute(text(f'SET LOCAL search_path TO "{schema_a}"'))
                inside = conn.execute(text("SHOW search_path")).scalar()
                assert inside == schema_a

            # After transaction commit on the exact same pooled connection, search_path resets
            after_commit = conn.execute(text("SHOW search_path")).scalar()
            assert schema_a not in after_commit
    finally:
        single_conn_engine.dispose()
