"""Database tests use a real PostgreSQL with one disposable schema per test."""

import os
from collections.abc import Iterator
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo

from datasheet_agent.database import Database


@pytest.fixture
def database(monkeypatch: pytest.MonkeyPatch) -> Iterator[Database]:
    url = os.environ.get("DATASHEET_TEST_DATABASE_URL")
    if not url:
        pytest.fail("Database tests require DATASHEET_TEST_DATABASE_URL (see README)")
    schema = "test_" + uuid4().hex
    with psycopg.connect(url, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        test_url = make_conninfo(url, options=f"-c search_path={schema}")
        monkeypatch.setenv("DATASHEET_DATABASE_URL", test_url)
        db = Database(test_url)
        try:
            db.open()
            yield db
        finally:
            db.close()
            admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
