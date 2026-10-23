"""Database tests use a real PostgreSQL with one disposable schema per test."""

import os
from collections.abc import Iterator
from datetime import datetime, timezone
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo

from datasheet_agent.database import Database
from datasheet_agent.domain import SRMSource


@pytest.fixture
def srm_source() -> SRMSource:
    return SRMSource(
        item_no="002010300023",
        item_uuid="4380972",
        item_name="1206封装贴片保险管",
        brand_name="BETTER",
        brand_style="1252100002ZT",
        srm_mpn="M22052000017",
        supplier_no="44050100",
        supplier_name="东莞市贝特电子科技股份有限公司",
        supplier_record_id="108147988",
        material_status="PL",
        attachment_field="specwordFile",
        original_file_name="贝特-规格书-1252100002ZT.pdf",
        file_url="https://files.test/manual.pdf",
        param_raw="额定电压:Nom24(V);额定电流:Nom10(A);",
        fetched_at=datetime.now(timezone.utc),
    )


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
