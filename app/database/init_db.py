"""Database initialization utility and CLI entrypoint."""

from sqlalchemy.engine import Engine

import app.models  # noqa: F401  Ensure all ORM models are registered on Base.metadata
from app.database.session import Base, engine


def init_db(target_engine: Engine | None = None) -> None:
    """Create all database tables if they do not already exist."""
    bind_engine = target_engine or engine
    Base.metadata.create_all(bind=bind_engine)


if __name__ == "__main__":
    init_db()
    print("Database tables initialized successfully.")
