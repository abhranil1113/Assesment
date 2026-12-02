import re
from sqlalchemy import select, text

from app.database.base import Base
from app.database.session import engine, get_public_session, get_tenant_session
from app.models.booking import Booking
from app.models.table import RestaurantTable
from app.models.tenant import Tenant

_SCHEMA_RE = re.compile(r"^[a-z][a-z0-9_]{1,62}$")
_RESERVED_SCHEMAS = {"public", "information_schema"}


def validate_schema_name(schema_name: str) -> str:
    """Validate that schema_name is a safe PostgreSQL identifier."""
    if (
        not _SCHEMA_RE.match(schema_name)
        or schema_name in _RESERVED_SCHEMAS
        or schema_name.startswith("pg_")
    ):
        raise ValueError(f"Invalid tenant schema name: {schema_name!r}")
    return schema_name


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
    """Create a new tenant record, its isolated PostgreSQL schema, and its tables."""
    validate_schema_name(schema_name)
    if not api_token or not api_token.strip():
        raise ValueError("api_token must not be empty")

    with get_public_session() as session:
        tenant = Tenant(
            name=name.strip(),
            schema_name=schema_name,
            api_token=api_token.strip(),
            is_active=True,
        )
        session.add(tenant)
        session.flush()
        session.expunge(tenant)

    with engine.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{schema_name}"'))
        Base.metadata.create_all(
            bind=conn.execution_options(schema_translate_map={None: schema_name}),
            tables=[RestaurantTable.__table__, Booking.__table__],
        )

    if initial_tables:
        with get_tenant_session(schema_name) as session:
            for table_number, capacity in initial_tables:
                session.add(
                    RestaurantTable(table_number=table_number, capacity=capacity)
                )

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
            provision_tenant(
                name=name,
                schema_name=schema_name,
                api_token=token,
                initial_tables=tables,
            )
