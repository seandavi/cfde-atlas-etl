"""Flow: match affiliation strings to ROR organizations (#89).

Candidates are the distinct author affiliations in graph.v_authorship plus every
RePORTER grant organization, most frequent first, minus strings already in
raw.ror_affiliation_match. Each run matches at most `limit` new strings
(env ROR_MATCH_LIMIT, default 5000) so the weekly load fills the cache
gradually; results are flushed in batches so an interrupted run keeps its work.

Each string is sent as sources.ror.ror_query(affiliation) and a chosen match is kept only
if it passes the name guard (sources.ror.shares_name, #127). Rows matched before that
(query NULL) are re-matched first when their query would change; the rest are re-checked
against the guard from the stored response, without calling ROR.

    uv run python -m cfde_atlas_etl.flows.ror_match --limit 1000
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from typing import Any

import httpx
import psycopg

from cfde_atlas_etl.config import get_settings
from cfde_atlas_etl.runlog import flow
from cfde_atlas_etl.sinks.postgres import _executemany
from cfde_atlas_etl.sources.ror import match, ror_query, summarize

logger = logging.getLogger(__name__)

CONCURRENCY = 4
PAUSE_SECONDS = 0.5  # 4 workers x 2/s stays well under ROR's ~2000 requests / 5 min
BATCH = 250

CANDIDATES_SQL = """
WITH cand AS (
    SELECT affiliation, count(*) AS n FROM graph.v_authorship
    WHERE affiliation IS NOT NULL AND length(trim(affiliation)) > 3
    GROUP BY affiliation
    UNION ALL
    SELECT graph.reporter_org_affiliation(source -> 'organization'), 1000000
    FROM graph.v_grant_details WHERE source -> 'organization' ->> 'org_name' IS NOT NULL
)
SELECT affiliation FROM cand c
WHERE NOT EXISTS (SELECT 1 FROM raw.ror_affiliation_match r WHERE r.affiliation = c.affiliation)
GROUP BY affiliation
ORDER BY max(n) DESC, affiliation
LIMIT %s
"""

UPSERT_SQL = """
INSERT INTO raw.ror_affiliation_match
    (affiliation, query, rejected, chosen, ror_id, ror_name, country, score, top_ror_id,
     top_score, response, fetched_at)
VALUES (%(affiliation)s, %(query)s, %(rejected)s, %(chosen)s, %(ror_id)s, %(ror_name)s,
        %(country)s, %(score)s, %(top_ror_id)s, %(top_score)s, %(response)s, NOW())
ON CONFLICT (affiliation) DO UPDATE SET
    query = EXCLUDED.query, rejected = EXCLUDED.rejected, chosen = EXCLUDED.chosen, ror_id = EXCLUDED.ror_id, ror_name = EXCLUDED.ror_name,
    country = EXCLUDED.country, score = EXCLUDED.score, top_ror_id = EXCLUDED.top_ror_id,
    top_score = EXCLUDED.top_score, response = EXCLUDED.response, fetched_at = NOW();
"""

# Re-check of a pre-#127 row from its stored response; fetched_at stays the ROR call's time.
RECHECK_SQL = """
UPDATE raw.ror_affiliation_match SET
    query = %(query)s, rejected = %(rejected)s, chosen = %(chosen)s, ror_id = %(ror_id)s,
    ror_name = %(ror_name)s, country = %(country)s, score = %(score)s
WHERE affiliation = %(affiliation)s
"""


async def load_candidates(limit: int) -> list[str]:
    settings = get_settings()
    async with (
        await psycopg.AsyncConnection.connect(settings.database_url) as conn,
        conn.cursor() as cur,
    ):
        await cur.execute(CANDIDATES_SQL, (limit,))
        return [r[0] for r in await cur.fetchall()]


async def recheck() -> tuple[list[str], int]:
    """Pre-#127 rows (query NULL): returns the strings whose query changed, to re-match,
    and re-checks the others against the guard in place. Returns (to re-match, re-checked)."""
    settings = get_settings()
    async with (
        await psycopg.AsyncConnection.connect(settings.database_url) as conn,
        conn.cursor() as cur,
    ):
        await cur.execute(
            "SELECT affiliation, response FROM raw.ror_affiliation_match WHERE query IS NULL"
        )
        rows = await cur.fetchall()
    rematch = [a for a, _ in rows if ror_query(a) != a]
    same: list[dict[str, object]] = [
        summarize(a, resp or {}, a) for a, resp in rows if ror_query(a) == a
    ]
    return rematch, await _executemany(RECHECK_SQL, same)


async def write(rows: list[dict[str, Any]]) -> int:
    payloads: list[dict[str, object]] = [{**r, "response": json.dumps(r["response"])} for r in rows]
    return await _executemany(UPSERT_SQL, payloads)


@flow("ror-match")
async def ror_match(limit: int | None = None) -> dict[str, int]:
    limit = limit or int(os.environ.get("ROR_MATCH_LIMIT", "5000"))
    rematch, rechecked = await recheck()
    todo = rematch + await load_candidates(limit)
    logger.info(
        "Matching %d affiliation strings against ROR (%d re-matches); %d re-checked",
        len(todo),
        len(rematch),
        rechecked,
    )

    counts = dict.fromkeys(("matched", "chosen", "failed"), 0)
    counts["rechecked"] = rechecked
    pending: list[dict[str, Any]] = []
    sem = asyncio.Semaphore(CONCURRENCY)
    lock = asyncio.Lock()

    async def one(client: httpx.AsyncClient, affiliation: str) -> None:
        async with sem:
            try:
                row = await match(client, affiliation)
            except httpx.HTTPError as exc:
                counts["failed"] += 1
                logger.warning("ROR match failed for %r: %s", affiliation[:80], exc)
                return
            await asyncio.sleep(PAUSE_SECONDS)
        counts["matched"] += 1
        counts["chosen"] += int(row["chosen"])
        async with lock:
            pending.append(row)
            if len(pending) >= BATCH:
                batch = pending[:]
                pending.clear()
                await write(batch)

    async with httpx.AsyncClient(timeout=30.0) as client:
        await asyncio.gather(*(one(client, a) for a in todo))
    await write(pending)
    logger.info("ror_match done: %s", counts)
    return counts


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--limit", type=int, default=None)
    a = p.parse_args()
    print(asyncio.run(ror_match(a.limit)))
