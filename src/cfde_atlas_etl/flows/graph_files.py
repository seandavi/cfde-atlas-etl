"""Build the graph as parquet files, load them into Postgres, log parity.

Runs cfde_atlas_etl.graph_build after refresh_graph in flows.load_all; standalone:

    uv run python -m cfde_atlas_etl.flows.graph_files
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from cfde_atlas_etl import graph_build
from cfde_atlas_etl.config import get_settings
from cfde_atlas_etl.runlog import flow

logger = logging.getLogger(__name__)


@flow("graph-files")
async def graph_files() -> dict[str, Any]:
    url = get_settings().database_url
    m = await asyncio.to_thread(graph_build.build, url)
    logger.info("graph files built: %s", m["counts"])
    loaded = await asyncio.to_thread(graph_build.load_postgres, url)
    logger.info("graph.n_* / graph.e_* loaded: %s", loaded)
    diffs = [r for r in await asyncio.to_thread(graph_build.parity, url) if r["diff"]]
    if diffs:
        logger.warning("graph files vs graph.nodes/edges differ: %s", diffs)
    return {"manifest": m, "loaded": loaded, "parity_diffs": diffs}


if __name__ == "__main__":
    print(asyncio.run(graph_files()))
