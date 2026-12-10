"""Build the graph as parquet files and load them into Postgres (graph.n_* / graph.e_*
tables and the graph.nodes / graph.edges views over them).

Runs cfde_atlas_etl.graph_build near the end of flows.load_all; standalone:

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
async def graph_files(load: bool = True) -> dict[str, Any]:
    """Build the files; load them into Postgres unless `load` is False."""
    url = get_settings().database_url
    m = await asyncio.to_thread(graph_build.build, url)
    logger.info("graph files built: %s", m["counts"])
    if not load:
        return {"manifest": m}
    loaded = await asyncio.to_thread(graph_build.load_postgres, url)
    logger.info("graph.n_* / graph.e_* loaded: %s", loaded)
    return {"manifest": m, "loaded": loaded}


if __name__ == "__main__":
    print(asyncio.run(graph_files()))
