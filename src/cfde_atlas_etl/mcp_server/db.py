"""Read-only Postgres access for the MCP server.

Three layers keep it read-only, any one of which suffices:
- the server connects as a role with SELECT-only grants (deploy/mcp/readonly_role.sql);
- every query runs in a READ ONLY transaction with a statement timeout;
- `run_query` accepts only a single SELECT/WITH/TABLE/VALUES statement, wrapped in a row cap.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import date, datetime
from decimal import Decimal
from typing import Any, LiteralString, cast

from psycopg import sql as pgsql
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

SCHEMAS: tuple[str, ...] = ("analytics", "graph", "c2m2")
DEFAULT_LIMIT = 200
MAX_LIMIT = 5000
STATEMENT_TIMEOUT_MS = 30_000

_ALLOWED = re.compile(r"^\s*(SELECT|WITH|TABLE|VALUES)\b", re.IGNORECASE)
_COMMENTS = re.compile(r"--[^\n]*|/\*.*?\*/", re.DOTALL)


def clean_sql(sql: str) -> str:
    """Validate a user query: one read-only statement. Returns it without trailing semicolons."""
    body = _COMMENTS.sub(" ", sql).strip().rstrip(";").strip()
    if not _ALLOWED.match(body):
        raise ValueError("Only read-only queries are allowed: SELECT, WITH, TABLE or VALUES.")
    if ";" in _strip_strings(body):
        raise ValueError("Send one statement at a time.")
    return body


def _strip_strings(sql: str) -> str:
    """Drop quoted literals and identifiers so a ';' inside them doesn't count."""
    return re.sub(r"'(?:[^']|'')*'|\"(?:[^\"]|\"\")*\"", "''", sql)


def clamp_limit(limit: int | None) -> int:
    return max(1, min(int(limit or DEFAULT_LIMIT), MAX_LIMIT))


def jsonable(value: Any) -> Any:
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, dict):
        return {k: jsonable(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [jsonable(v) for v in value]
    return value


class Database:
    def __init__(self, url: str, *, min_size: int = 1, max_size: int = 8) -> None:
        self.pool = ConnectionPool(
            url,
            min_size=min_size,
            max_size=max_size,
            kwargs={
                "options": f"-c statement_timeout={STATEMENT_TIMEOUT_MS} "
                "-c default_transaction_read_only=on",
                "application_name": "cfde-atlas-mcp",
            },
            open=True,
        )

    def close(self) -> None:
        self.pool.close()

    def fetch(
        self,
        query: str | pgsql.Composed | pgsql.SQL,
        params: Sequence[Any] | dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        with self.pool.connection() as conn:
            conn.read_only = True
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(cast(LiteralString, query) if isinstance(query, str) else query, params)
                rows = cur.fetchall() if cur.description else []
        return [jsonable(dict(r)) for r in rows]

    def run_query(self, sql: str, limit: int | None = None) -> dict[str, Any]:
        body = clean_sql(sql)
        n = clamp_limit(limit)
        wrapped = pgsql.SQL("SELECT * FROM ({}) AS _q LIMIT {}").format(
            pgsql.SQL(cast(LiteralString, body)), pgsql.Literal(n + 1)
        )
        rows = self.fetch(wrapped)
        return {"rows": rows[:n], "row_count": min(len(rows), n), "truncated": len(rows) > n}
