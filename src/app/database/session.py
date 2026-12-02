from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.config.settings import settings

settings.validate()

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
    """Yield a session pinned to a single tenant schema via SET LOCAL search_path."""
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
