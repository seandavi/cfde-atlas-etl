"""Read-only Postgres access for the MCP server.

Three layers keep it read-only, any one of which suffices:
- the server connects as a role with SELECT-only grants (deploy/mcp/readonly_role.sql);
- every query runs in a READ ONLY transaction with a statement timeout;
- `run_query` accepts only a single SELECT/WITH/TABLE/VALUES statement, wrapped in a row cap.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from datetime import date, datetime
from decimal import Decimal
from typing import Any, LiteralString, cast

from opentelemetry.instrumentation.utils import suppress_instrumentation
from psycopg import Connection, IsolationLevel
from psycopg import sql as pgsql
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


MAX_CELL_CHARS = 20_000
MAX_RESPONSE_CHARS = 2_000_000


def _cap_cell(value: Any) -> Any:
    if isinstance(value, str) and len(value) > MAX_CELL_CHARS:
        return value[:MAX_CELL_CHARS] + f"... [truncated, {len(value)} chars]"
    return value


def _reset(conn: Connection[Any]) -> None:
    """Drop whatever a caller's SQL left on a pooled connection (set_config, advisory locks, ...)."""
    conn.autocommit = True
    with suppress_instrumentation():  # no orphan trace per pool checkin
        conn.execute("DISCARD ALL")
    conn.autocommit = False


class Database:
    def __init__(self, url: str, *, min_size: int = 1, max_size: int = 8) -> None:
        # max_size doubles as admission control: at most this many queries run at once.
        self.pool = ConnectionPool(
            url,
            min_size=min_size,
            max_size=max_size,
            timeout=20,
            reset=_reset,
            kwargs={
                "options": f"-c statement_timeout={STATEMENT_TIMEOUT_MS} "
                "-c default_transaction_read_only=on -c work_mem=32MB",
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
        *,
        max_rows: int | None = None,
    ) -> list[dict[str, Any]]:
        """Run one statement in a READ ONLY, REPEATABLE READ transaction.

        Always uses the extended query protocol, under which PostgreSQL rejects a second
        statement, whatever the validator in `clean_sql` missed.
        """
        q = cast(LiteralString, query) if isinstance(query, str) else query
        with self.pool.connection() as conn:
            conn.read_only = True
            conn.isolation_level = IsolationLevel.REPEATABLE_READ
            with conn.cursor() as cur:
                # binary=True makes psycopg use the extended protocol even without parameters
                # (it would otherwise send parameterless queries as a simple-protocol batch).
                cur.execute(q, params, binary=True)
                if not cur.description:
                    return []
                names = [d.name for d in cur.description]
                if len(set(names)) != len(names):
                    dupes = sorted({n for n in names if names.count(n) > 1})
                    raise ValueError(
                        f"Duplicate column names {dupes}: give each output column a unique alias."
                    )
                rows = cur.fetchmany(max_rows) if max_rows else cur.fetchall()
        out: list[dict[str, Any]] = []
        size = 0
        for r in rows:
            row = {k: _cap_cell(jsonable(v)) for k, v in zip(names, r, strict=True)}
            size += len(json.dumps(row, default=str))
            if size > MAX_RESPONSE_CHARS:
                raise ResponseTooLarge(len(out))
            out.append(row)
        return out

    def run_query(self, sql: str, limit: int | None = None) -> dict[str, Any]:
        body = clean_sql(sql)
        n = clamp_limit(limit)
        wrapped = pgsql.SQL("SELECT * FROM ({}) AS _q LIMIT %(lim)s").format(
            pgsql.SQL(cast(LiteralString, body))
        )
        try:
            rows = self.fetch(wrapped, {"lim": n + 1}, max_rows=n + 1)
        except ResponseTooLarge as exc:
            raise ValueError(
                f"Result exceeds {MAX_RESPONSE_CHARS:,} characters after {exc.rows} rows: "
                "select fewer columns, aggregate, or lower `limit`."
            ) from exc
        return {"rows": rows[:n], "row_count": min(len(rows), n), "truncated": len(rows) > n}


class ResponseTooLarge(Exception):
    def __init__(self, rows: int) -> None:
        super().__init__(rows)
        self.rows = rows
