import os
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url

from career_agent.storage import database


@pytest.fixture
def database_target(tmp_path):
    configured = os.getenv("CAREER_AGENT_POSTGRES_TEST_URL")
    if not configured:
        yield f"sqlite:///{(tmp_path / 'test.db').as_posix()}"
        return
    base = make_url(configured)
    if base.get_backend_name() != "postgresql" or base.database != "career_agent_test":
        raise ValueError("Integration tests require a dedicated career_agent_test database")
    schema = "test_" + uuid4().hex
    url = base.update_query_dict({"options": f"-csearch_path={schema}"})
    scoped = url.render_as_string(hide_password=False)
    database_base = database(configured)
    with database_base.begin() as conn:
        conn.execute(text(f"CREATE SCHEMA {schema}"))
    try:
        yield scoped
    finally:
        database(scoped).dispose()
        with database_base.begin() as conn:
            conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
