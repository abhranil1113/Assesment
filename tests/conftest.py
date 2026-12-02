import sys
import uuid
from pathlib import Path

import pytest
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from app.database.session import engine, get_public_session  # noqa: E402
from app.models.tenant import Tenant  # noqa: E402
from app.services.tenant_service import provision_tenant  # noqa: E402


@pytest.fixture()
def isolated_tenants():
    """Provision two isolated test restaurant schemas and clean them up after."""
    suffix = uuid.uuid4().hex[:8]
    schema_a = f"test_alpha_{suffix}"
    schema_b = f"test_beta_{suffix}"
    token_a = f"tok_test_a_{suffix}"
    token_b = f"tok_test_b_{suffix}"

    tenant_a = provision_tenant(
        name="Test Alpha",
        schema_name=schema_a,
        api_token=token_a,
        initial_tables=[("T1", 4), ("T2", 2)],
    )
    tenant_b = provision_tenant(
        name="Test Beta",
        schema_name=schema_b,
        api_token=token_b,
        initial_tables=[("T1", 6)],
    )

    yield {
        "a": tenant_a,
        "b": tenant_b,
        "extra_schemas": [],
    }

    all_schemas = [schema_a, schema_b]
    with engine.begin() as conn:
        for schema in all_schemas:
            conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))

    with get_public_session() as session:
        session.query(Tenant).filter(Tenant.schema_name.in_(all_schemas)).delete(
            synchronize_session=False
        )
