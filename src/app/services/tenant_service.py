from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.base import Base
from app.database.session import engine, get_public_session, validate_schema_name
from app.models.booking import Booking
from app.models.table import RestaurantTable
from app.models.tenant import Tenant


def resolve_tenant(token: str) -> Tenant:
    """Resolve an active Tenant from its fixed API token."""
    if not token or not token.strip():
        raise PermissionError("Missing API token")

    with get_public_session() as session:
        tenant = session.execute(
            select(Tenant).where(
                Tenant.api_token == token.strip(),
                Tenant.is_active.is_(True),
            )
        ).scalar_one_or_none()

        if tenant is None:
            raise PermissionError("Invalid or inactive API token")

        session.expunge(tenant)
        return tenant


def provision_tenant(
    name: str,
    schema_name: str,
    api_token: str,
    initial_tables: list[tuple[str, int]] | None = None,
) -> Tenant:
    """Atomically create a tenant record, its PostgreSQL schema, tables, and seed tables.

    All DDL and DML run inside a single PostgreSQL transaction so any failure
    rolls back both the public.tenants row and the schema/tables cleanly.
    """
    validate_schema_name(schema_name)
    if not name or not name.strip():
        raise ValueError("Tenant name must not be empty")
    if not api_token or not api_token.strip():
        raise ValueError("api_token must not be empty")

    with engine.begin() as conn:
        has_ext = conn.execute(
            text("SELECT 1 FROM pg_extension WHERE extname = 'btree_gist'")
        ).scalar_one_or_none()
        if not has_ext:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS btree_gist"))

        with Session(bind=conn, autoflush=False, autocommit=False) as session:
            tenant = Tenant(
                name=name.strip(),
                schema_name=schema_name,
                api_token=api_token.strip(),
                is_active=True,
            )
            session.add(tenant)
            session.flush()

            conn.execute(text(f'CREATE SCHEMA "{schema_name}"'))
            Base.metadata.create_all(
                bind=conn.execution_options(schema_translate_map={None: schema_name}),
                tables=[RestaurantTable.__table__, Booking.__table__],
            )

            if initial_tables:
                session.execute(text(f'SET LOCAL search_path TO "{schema_name}"'))
                for table_number, capacity in initial_tables:
                    session.add(
                        RestaurantTable(table_number=table_number, capacity=capacity)
                    )
                session.flush()

            session.expunge(tenant)
            return tenant


def seed_initial_tenants() -> None:
    """Idempotently seed two initial restaurants for TableTap."""
    defaults = [
        (
            "Bistro Alpha",
            "bistro_alpha",
            "tok_bistro_alpha_001",
            [("T1", 2), ("T2", 4), ("T3", 6)],
        ),
        (
            "Trattoria Beta",
            "trattoria_beta",
            "tok_trattoria_beta_002",
            [("T1", 2), ("T2", 4), ("T3", 8)],
        ),
    ]

    with get_public_session() as session:
        existing = set(session.execute(select(Tenant.schema_name)).scalars().all())

    for name, schema_name, token, tables in defaults:
        if schema_name not in existing:
            try:
                provision_tenant(
                    name=name,
                    schema_name=schema_name,
                    api_token=token,
                    initial_tables=tables,
                )
            except IntegrityError:
                # Another worker/process seeded the same initial tenant concurrently
                pass
