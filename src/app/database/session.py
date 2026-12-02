import re
from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.config.settings import settings

settings.validate()

_SCHEMA_RE = re.compile(r"^[a-z][a-z0-9_]{1,62}$")
_RESERVED_SCHEMAS = {"public", "information_schema"}


def validate_schema_name(schema_name: str) -> str:
    """Validate that schema_name is a safe PostgreSQL identifier."""
    if (
        not isinstance(schema_name, str)
        or not _SCHEMA_RE.match(schema_name)
        or schema_name in _RESERVED_SCHEMAS
        or schema_name.startswith("pg_")
    ):
        raise ValueError(f"Invalid tenant schema name: {schema_name!r}")
    return schema_name


engine = create_engine(settings.DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


@contextmanager
def get_public_session() -> Iterator[Session]:
    """Yield a session using the default public schema (for tenant lookup)."""
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


@contextmanager
def get_tenant_session(schema_name: str) -> Iterator[Session]:
    """Yield a session pinned exclusively to a single tenant schema via SET LOCAL search_path."""
    validate_schema_name(schema_name)
    session = SessionLocal()
    try:
        session.execute(text(f'SET LOCAL search_path TO "{schema_name}"'))
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
