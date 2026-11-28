"""Create the single-owner workflow records."""

import sqlalchemy as sa
from alembic import op

revision = "0002_workflow"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "workspace",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("lock_version", sa.Integer, nullable=False),
        sa.Column("data", sa.JSON, nullable=False),
    )
    op.execute(sa.text("INSERT INTO workspace (id, lock_version, data) VALUES (1, 0, '{}')"))
    op.create_table(
        "jobs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("source", sa.String(120), nullable=False),
        sa.Column("external_id", sa.String(180), nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("data", sa.JSON, nullable=False),
        sa.UniqueConstraint("source", "external_id"),
    )
    op.create_table(
        "job_versions",
        sa.Column("job_id", sa.String(36), sa.ForeignKey("jobs.id"), primary_key=True),
        sa.Column("version", sa.Integer, primary_key=True),
        sa.Column("data", sa.JSON, nullable=False),
    )
    op.create_table(
        "applications",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("job_id", sa.String(36), sa.ForeignKey("jobs.id"), unique=True, nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("data", sa.JSON, nullable=False),
    )
    op.create_index("ix_applications_status", "applications", ["status"])
    op.create_table(
        "snapshots",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "application_id", sa.String(36), sa.ForeignKey("applications.id"), nullable=False,
        ),
        sa.Column("data", sa.JSON, nullable=False),
    )
    op.create_index("ix_snapshots_application_id", "snapshots", ["application_id"])
    op.create_table(
        "events",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("kind", sa.String(50), nullable=False),
        sa.Column("data", sa.JSON, nullable=False),
    )
    op.create_table(
        "outbox",
        sa.Column("id", sa.String(120), primary_key=True),
        sa.Column("status", sa.String(25), nullable=False),
        sa.Column("data", sa.JSON, nullable=False),
    )
    op.create_table(
        "mock_receipts",
        sa.Column("attempt", sa.String(36), primary_key=True),
        sa.Column("data", sa.JSON, nullable=False),
    )


def downgrade() -> None:
    for table in (
        "mock_receipts", "outbox", "events", "snapshots", "applications",
        "job_versions", "jobs", "workspace",
    ):
        op.drop_table(table)
