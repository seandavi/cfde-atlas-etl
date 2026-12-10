"""Flow: 4DN experiment sets (one search call) -> staged files (#117).

    <DATA_DIR>/raw/4dn/<YYYY-MM-DD>/experiment_sets.ndjson.gz

Each released ExperimentSetReplicate with its award, lab, producing publication
(`produced_in_pub`), every publication listing it (`publications_of_set`), its
experiments and its external references (GEO, SRA, ENCODE). The graph build reads it
for dataset -> grant, paper -> dataset and dataset -> dataset edges.

    uv run python -m cfde_atlas_etl.flows.fourdn
"""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
from typing import Any

import httpx

from cfde_atlas_etl.runlog import flow, retry
from cfde_atlas_etl.staging import stage

logger = logging.getLogger(__name__)

URL = "https://data.4dnucleome.org/search/"
FIELDS = [
    "accession",
    "display_title",
    "award.name",
    "award.project",
    "lab.display_title",
    "produced_in_pub.ID",
    "publications_of_set.ID",
    "experiments_in_set.accession",
    "external_references",
    "public_release",
    "last_modified.date_modified",
]
PARAMS: dict[str, str | list[str]] = {
    "type": "ExperimentSetReplicate",
    "status": "released",
    "limit": "all",
    "field": FIELDS,
}


@retry(3, 30)
async def fetch_sets(client: httpx.AsyncClient) -> list[dict[str, Any]]:
    r = await client.get(URL, params=PARAMS, headers={"Accept": "application/json"})
    r.raise_for_status()
    body = r.json()
    sets = body["@graph"]
    if len(sets) != body["total"]:  # limit=all should return everything in one page
        raise RuntimeError(f"4DN search returned {len(sets)} of {body['total']} sets")
    return sets


@flow("fourdn")
async def fourdn() -> dict[str, int]:
    async with httpx.AsyncClient(timeout=300, headers={"User-Agent": "cfde-atlas-etl"}) as client:
        sets = await fetch_sets(client)
    fetched_at = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
    with stage("4dn", meta={"endpoint": URL, "params": PARAMS}) as run:
        run.write_ndjson("experiment_sets", ({**s, "fetched_at": fetched_at} for s in sets))
    logger.info("4DN: %d experiment sets staged in %s", len(sets), run.path)
    return {"experiment_sets": len(sets)}


if __name__ == "__main__":
    asyncio.run(fourdn())
