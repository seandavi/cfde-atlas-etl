"""Rebuild graph.nodes / graph.edges (#87).

Runs graph.refresh() (migration 0039) and logs node/edge counts by kind. Called
near the end of flows.load_all; standalone:

    uv run python -m cfde_atlas_etl.flows.refresh_graph
"""

from __future__ import annotations

import asyncio
import logging

import psycopg

from cfde_atlas_etl.config import get_settings
from cfde_atlas_etl.runlog import flow

logger = logging.getLogger(__name__)


@flow("refresh-graph")
async def refresh_graph() -> dict[str, int]:
    settings = get_settings()
    async with (
        await psycopg.AsyncConnection.connect(settings.database_url) as conn,
        conn.cursor() as cur,
    ):
        await cur.execute("SELECT graph.refresh()")
        await cur.execute(
            "SELECT 'node:' || kind, count(*) FROM graph.nodes GROUP BY kind "
            "UNION ALL SELECT 'edge:' || kind, count(*) FROM graph.edges GROUP BY kind"
        )
        counts = {str(k): int(n) for k, n in await cur.fetchall()}
        await cur.execute("SELECT count(*) FROM graph.dangling_edges")
        row = await cur.fetchone()
        counts["dangling_edges"] = int(row[0]) if row else 0
        await conn.commit()
    if counts["dangling_edges"]:
        logger.warning("graph has %d dangling edges", counts["dangling_edges"])
    logger.info("graph refreshed: %s", counts)
    return counts


if __name__ == "__main__":
    print(asyncio.run(refresh_graph()))
