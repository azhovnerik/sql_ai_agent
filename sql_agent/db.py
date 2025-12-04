# sql_agent/db.py
from __future__ import annotations

import os
from typing import Any

import psycopg
from psycopg.rows import dict_row

from .models import SqlQueryResult
from .sql_security import rewrite_sql


def get_connection_dsn() -> str:
    """
    Get database DSN from environment variable.
    Example:
      export DATABASE_DSN="postgresql://user:pass@localhost:5432/sql_agent"
    """
    dsn = os.getenv("DATABASE_DSN")
    if not dsn:
        raise RuntimeError("DATABASE_DSN env var is not set")
    return dsn


def execute_sql_safe(sql: str) -> SqlQueryResult:
    """
    Execute SQL with security rules applied.
    """
    secured_sql = rewrite_sql(sql)

    try:
        with psycopg.connect(get_connection_dsn()) as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(secured_sql)
                rows: list[dict[str, Any]] = []
                row_count = 0

                if cur.description is not None:
                    rows = list(cur.fetchall())
                    row_count = len(rows)
                else:
                    row_count = cur.rowcount if cur.rowcount is not None else 0

        return SqlQueryResult(
            executed_sql=secured_sql,
            rows=rows,
            row_count=row_count,
        )
    except Exception as exc:  # noqa: BLE001
        return SqlQueryResult(
            executed_sql=secured_sql,
            rows=[],
            row_count=0,
            error=str(exc),
        )
