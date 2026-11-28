import os
from contextlib import contextmanager
from functools import lru_cache

from sqlalchemy import (
    JSON,
    Column,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    UniqueConstraint,
    create_engine,
    event,
    update,
)

metadata = MetaData()
workspace = Table(
    "workspace", metadata,
    Column("id", Integer, primary_key=True),
    Column("lock_version", Integer, nullable=False),
    Column("data", JSON, nullable=False),
)
jobs = Table(
    "jobs", metadata,
    Column("id", String(36), primary_key=True),
    Column("source", String(120), nullable=False),
    Column("external_id", String(180), nullable=False),
    Column("version", Integer, nullable=False),
    Column("data", JSON, nullable=False),
    UniqueConstraint("source", "external_id"),
)
job_versions = Table(
    "job_versions", metadata,
    Column("job_id", ForeignKey("jobs.id"), primary_key=True),
    Column("version", Integer, primary_key=True),
    Column("data", JSON, nullable=False),
)
applications = Table(
    "applications", metadata,
    Column("id", String(36), primary_key=True),
    Column("job_id", ForeignKey("jobs.id"), unique=True, nullable=False),
    Column("status", String(32), nullable=False, index=True),
    Column("data", JSON, nullable=False),
)
snapshots = Table(
    "snapshots", metadata,
    Column("id", String(36), primary_key=True),
    Column("application_id", ForeignKey("applications.id"), nullable=False, index=True),
    Column("data", JSON, nullable=False),
)
events = Table(
    "events", metadata,
    Column("id", Integer, primary_key=True),
    Column("kind", String(50), nullable=False),
    Column("data", JSON, nullable=False),
)
outbox = Table(
    "outbox", metadata,
    Column("id", String(120), primary_key=True),
    Column("status", String(25), nullable=False),
    Column("data", JSON, nullable=False),
)
receipts = Table(
    "mock_receipts", metadata,
    Column("attempt", String(36), primary_key=True),
    Column("data", JSON, nullable=False),
)


def database_url() -> str:
    return os.getenv("DATABASE_URL", "sqlite:///career-agent.db")


@lru_cache
def database(url: str):
    engine = create_engine(url, pool_pre_ping=True)
    if engine.dialect.name == "sqlite":
        @event.listens_for(engine, "connect")
        def enable_foreign_keys(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")
    return engine


@contextmanager
def transaction(engine):
    # Serialize decisions for the single owner across web and worker processes.
    with engine.begin() as connection:
        connection.execute(
            update(workspace).where(workspace.c.id == 1).values(
                lock_version=workspace.c.lock_version + 1,
            ),
        )
        yield connection
