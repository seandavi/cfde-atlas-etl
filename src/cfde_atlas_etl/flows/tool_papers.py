"""Flow: papers whose full text names a CFDE tool -> raw.cfde_tool_paper (#153).

Loads the tool mentions that scripts/stage_lake.py staged (names: its CFDE_TOOLS), replacing
the table. Needs no lake access.

    uv run python -m cfde_atlas_etl.flows.tool_papers
"""

from __future__ import annotations

import asyncio

import duckdb
import psycopg

from cfde_atlas_etl.config import get_settings
from cfde_atlas_etl.runlog import flow
from cfde_atlas_etl.staging import latest


@flow("tool-papers", tables=("raw.cfde_tool_paper",))
async def tool_papers() -> int:
    run = latest("pmc_fulltext_mentions")
    rows = duckdb.sql(
        "SELECT tool, pmcid, pmid, year, in_methods, n_mentions "
        f"FROM '{run}/tool_mentions.parquet' LEFT JOIN '{run}/papers.parquet' USING (pmcid)"
    ).fetchall()
    if not rows:
        raise RuntimeError(f"no tool mentions in {run}")
    async with (
        await psycopg.AsyncConnection.connect(get_settings().database_url) as conn,
        conn.cursor() as cur,
    ):
        await cur.execute("DELETE FROM raw.cfde_tool_paper")
        async with cur.copy(
            "COPY raw.cfde_tool_paper (tool, pmcid, pmid, pub_year, in_methods, n_mentions) FROM STDIN"
        ) as copy:
            for row in rows:
                await copy.write_row(row)
    return len(rows)


if __name__ == "__main__":
    asyncio.run(tool_papers())
