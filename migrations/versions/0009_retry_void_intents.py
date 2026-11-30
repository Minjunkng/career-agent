"""Allow a new reviewed intent after a definite pre-send cancellation."""

import sqlalchemy as sa
from alembic import op

revision = "0009_retry_void_intents"
down_revision = "0008_import_provenance"
branch_labels = None
depends_on = None

CONVENTION = {"uq": "uq_%(table_name)s_%(column_0_name)s"}
ACTIVE_NAME = "uq_submission_attempts_active_application"
TABLE = "submission_attempts"


def upgrade():
    context = op.get_context()
    if context.dialect.name == "postgresql":
        op.drop_constraint("submission_attempts_application_id_key", TABLE, type_="unique")
    else:
        with op.batch_alter_table(TABLE, naming_convention=CONVENTION) as batch:
            batch.drop_constraint("uq_submission_attempts_application_id", type_="unique")
    active = sa.text("state <> 'void'")
    op.create_index(ACTIVE_NAME, TABLE, ["application_id"], unique=True,
                    postgresql_where=active, sqlite_where=active)


def downgrade():
    context = op.get_context()
    if not context.as_sql:
        multiple = op.get_bind().execute(sa.text(
            "SELECT application_id FROM submission_attempts GROUP BY application_id "
            "HAVING count(*) > 1 LIMIT 1",
        )).first()
        if multiple:
            raise RuntimeError("Restore a pre-upgrade backup to preserve cancelled intent history")
    op.drop_index(ACTIVE_NAME, table_name=TABLE)
    if context.dialect.name == "postgresql":
        op.create_unique_constraint("submission_attempts_application_id_key", TABLE,
                                    ["application_id"])
    else:
        with op.batch_alter_table(TABLE, naming_convention=CONVENTION) as batch:
            batch.create_unique_constraint("uq_submission_attempts_application_id",
                                           ["application_id"])
