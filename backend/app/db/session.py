from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.core.security import AuthenticatedUser, serialize_jwt_claims

_engine = create_engine(
    settings.sqlalchemy_database_url,
    pool_pre_ping=True,
    pool_recycle=300,
    pool_size=5,
    max_overflow=10,
    connect_args={
        "connect_timeout": 15,
        "keepalives": 1,
        "keepalives_idle": 30,
        "keepalives_interval": 10,
        "keepalives_count": 3,
    },
)
_SessionLocal = sessionmaker(bind=_engine, autocommit=False, autoflush=False)


@contextmanager
def rls_session(user: AuthenticatedUser) -> Iterator[Session]:
    """Open a DB transaction scoped to the authenticated user under PostgreSQL RLS."""
    db = _SessionLocal()
    try:
        db.execute(text("SET LOCAL ROLE authenticated"))
        db.execute(
            text("SELECT set_config('request.jwt.claim.sub', :sub, true)"),
            {"sub": str(user.id)},
        )
        db.execute(
            text("SELECT set_config('request.jwt.claim.email', :email, true)"),
            {"email": user.email},
        )
        db.execute(
            text("SELECT set_config('request.jwt.claims', :claims, true)"),
            {"claims": serialize_jwt_claims(user)},
        )
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


@contextmanager
def privileged_session() -> Iterator[Session]:
    """Restricted DB session for verified invitation acceptance only (bypasses RLS)."""
    db = _SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
