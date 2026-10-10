"""Shared PostgreSQL connections owned by the application lifecycle."""

from contextlib import AbstractContextManager
from typing import Any

from psycopg import Connection
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from datasheet_agent.config import Settings


class Database:
    def __init__(self, url: str) -> None:
        self.pool = ConnectionPool[Connection[dict[str, Any]]](
            url,
            open=False,
            min_size=1,
            max_size=10,
            timeout=10,
            kwargs={"row_factory": dict_row, "connect_timeout": 5},
            check=ConnectionPool.check_connection,
        )

    @classmethod
    def from_settings(cls, settings: Settings) -> "Database":
        if settings.database_url is None:
            raise ValueError("DATASHEET_DATABASE_URL is required; configure PostgreSQL")
        return cls(settings.database_url.get_secret_value())

    def open(self) -> None:
        self.pool.open()
        self.pool.wait(timeout=10)

    def close(self) -> None:
        self.pool.close()

    def connection(self) -> AbstractContextManager[Connection[dict[str, Any]]]:
        return self.pool.connection()
