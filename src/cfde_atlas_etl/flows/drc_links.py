"""Flow: do the assets registered with the DRC resolve? -> raw.drc_link_check (#155).

HEADs every registered file and code URL (raw.drc_file, raw.drc_code), falling back to a
one-byte ranged GET where HEAD is refused, and keeps one row per URL per day. Program, asset
type and version date are read from the file URLs, whose layout is
`<bucket>/<program>/<asset type>/<YYYY-MM-DD>/<file>`.

A 200 says the file exists, not that it is current or valid. S3 answers 403, not 404, for a
missing key in a bucket that can't be listed, so `access_denied` there can mean "gone".

    uv run python -m cfde_atlas_etl.flows.drc_links
"""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
import re
from collections import Counter, defaultdict
from typing import Any
from urllib.parse import unquote, urlsplit

import httpx
import psycopg

from cfde_atlas_etl.cfde_programs import load_registry
from cfde_atlas_etl.config import get_settings
from cfde_atlas_etl.runlog import flow

logger = logging.getLogger(__name__)

UA = {"User-Agent": "cfde-atlas-etl (github.com/seandavi/cfde-atlas-etl)"}
PER_HOST = 4
PAUSE_S = 0.1
RETRY_WAIT_S = 5.0
# URL folders that aren't a registry `drc` name (compared lower-case, without spaces).
FOLDER_ALIASES = {"ercc": "ExRNA", "mw": "Metabolomics", "lincs-sigs-2021": "LINCS"}

UPSERT_SQL = """
INSERT INTO raw.drc_link_check
    (link, checked_on, asset_kind, host, program, asset_type, file_date, outcome,
     http_status, method, content_length, error)
VALUES
    (%(link)s, current_date, %(asset_kind)s, %(host)s, %(program)s, %(asset_type)s,
     %(file_date)s, %(outcome)s, %(http_status)s, %(method)s, %(content_length)s, %(error)s)
ON CONFLICT (link, checked_on) DO UPDATE SET
    asset_kind = EXCLUDED.asset_kind, host = EXCLUDED.host, program = EXCLUDED.program,
    asset_type = EXCLUDED.asset_type, file_date = EXCLUDED.file_date,
    outcome = EXCLUDED.outcome, http_status = EXCLUDED.http_status, method = EXCLUDED.method,
    content_length = EXCLUDED.content_length, error = EXCLUDED.error, checked_at = now()
"""


def valid_url(url: str) -> bool:
    try:
        u = urlsplit(url)
        return u.scheme in ("http", "https") and "." in (u.hostname or "")
    except ValueError:
        return False


def parse_file_url(url: str, filetype: str | None) -> dict[str, Any]:
    """Host, program (registry `drc` name), asset type and version date of a file URL."""
    url = re.sub(r"^(https?://)+", "https://", url)  # a doubled scheme still names its program
    parts = [unquote(p) for p in url.split("/")[2:]]
    programs = {p.drc.lower().replace(" ", ""): p.drc for p in load_registry().programs}
    programs |= FOLDER_ALIASES
    folders = (p.lower().replace(" ", "") for p in parts[1:-1])
    try:
        date = dt.date.fromisoformat(next(p for p in parts if re.fullmatch(r"\d{4}-\d\d-\d\d", p)))
    except (StopIteration, ValueError):
        date = None
    return {
        "host": parts[0],
        "program": next((programs[f] for f in folders if f in programs), None),
        "asset_type": "KG Edges" if parts[-1].endswith(".edges.csv") else filetype,
        "file_date": date,
    }


def outcome(status: int) -> str:
    if 200 <= status < 300:
        return "resolvable"
    return {401: "access_denied", 403: "access_denied", 404: "not_found", 410: "not_found"}.get(
        status, "error"
    )


def _length(r: httpx.Response) -> int | None:
    # A ranged GET answers "Content-Range: bytes 0-0/<total>".
    total = (
        r.headers.get("content-range", "").rpartition("/")[2]
        if r.status_code == 206
        else r.headers.get("content-length", "")
    )
    return int(total) if total.isdigit() else None


async def check(client: httpx.AsyncClient, url: str) -> dict[str, Any]:
    """outcome, http_status, method, content_length, error of one URL. Never raises for HTTP."""
    out: dict[str, Any] = dict.fromkeys(("http_status", "method", "content_length", "error"))
    if re.search(r"[{}<>]", url):  # entity-page templates: .../gene/{gene.symbol}
        return out | {"outcome": "template"}
    if not valid_url(url):
        return out | {"outcome": "malformed_url"}
    for attempt in range(2):
        try:
            r = await client.head(url)
            out["method"] = "HEAD"
            if r.status_code >= 400:
                # Some servers refuse HEAD, or 404 it (physiomeproject.org).
                # Streamed: a server that ignores Range then costs nothing.
                async with client.stream("GET", url, headers={"Range": "bytes=0-0"}) as r:
                    out["method"] = "GET"
            out |= {
                "http_status": r.status_code,
                "content_length": _length(r),
                "error": None,
                "outcome": outcome(r.status_code),
            }
        except (httpx.HTTPError, httpx.InvalidURL) as exc:
            out |= {"error": f"{type(exc).__name__}: {exc}"[:300], "outcome": "error"}
        if out["outcome"] != "error":
            break
        if attempt == 0:
            await asyncio.sleep(RETRY_WAIT_S)
    return out


@flow("drc-links")
async def drc_links() -> dict[str, int]:
    async with (
        await psycopg.AsyncConnection.connect(get_settings().database_url) as conn,
        conn.cursor() as cur,
    ):
        await cur.execute(
            "SELECT 'file', link, filetype FROM raw.drc_file "
            "UNION ALL SELECT 'code', link, asset_type FROM raw.drc_code"
        )
        assets = await cur.fetchall()

    hosts: dict[str, asyncio.Semaphore] = defaultdict(lambda: asyncio.Semaphore(PER_HOST))

    async def one(kind: str, link: str, asset_type: str | None) -> dict[str, Any]:
        row = parse_file_url(link, asset_type)
        if kind == "code":  # code URLs have no program/type/date layout
            row |= {"program": None, "asset_type": asset_type, "file_date": None}
        async with hosts[row["host"]]:
            row |= await check(client, link)
            await asyncio.sleep(PAUSE_S)
        return row | {"link": link, "asset_kind": kind}

    async with httpx.AsyncClient(timeout=30.0, follow_redirects=True, headers=UA) as client:
        # by link: one registered as both file and code would hit the same primary key twice
        rows = list(
            {r["link"]: r for r in await asyncio.gather(*(one(*a) for a in assets))}.values()
        )

    for r in rows:
        if r["outcome"] not in ("resolvable", "template"):
            logger.warning("DRC asset %s (%s): %s", r["outcome"], r["http_status"], r["link"])
    async with (
        await psycopg.AsyncConnection.connect(get_settings().database_url) as conn,
        conn.cursor() as cur,
    ):
        await cur.executemany(UPSERT_SQL, rows)
    return {"checked": len(rows), **Counter(r["outcome"] for r in rows)}


if __name__ == "__main__":
    asyncio.run(drc_links())
