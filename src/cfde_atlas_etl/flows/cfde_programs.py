"""Flow: the CFDE program and center registry -> staged files, plus a drift check (#130).

The registry is cfde_atlas_etl/cfde_programs.yaml. This flow re-reads its sources and warns
(never fails) when they disagree with it:

- https://cfde.cloud/info/dcc: the partnered programs' /info/dcc/<drc> links vs the
  registry programs' `drc`;
- https://cfde.cloud/info/centers: the /info/centers/<drc> links vs the centers' `drc`.

It stages, for the graph build (resource nodes, resource_funded_by edges, grant labels):

    programs.ndjson.gz     the registry programs (components included) as in the YAML
    centers.ndjson.gz      the registry centers
    drc_dccs.ndjson.gz     CFDE Workbench current_dccs.tsv as fetched (DCC uuid, short_label,
                           cfde_partner, active, ...); the graph joins it to
                           analytics.drc_dcc_assets for the integration-matrix columns
    drc_centers.ndjson.gz  CFDE Workbench current_centers.tsv as fetched
    reporter.ndjson.gz     NIH RePORTER project records of the registry grants (latest
                           fiscal year per core project, parent records)

The manifest meta records the page diffs and the registry's `checked` date.

    uv run python -m cfde_atlas_etl.flows.cfde_programs
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any
from urllib.parse import unquote

import httpx

from cfde_atlas_etl.cfde_programs import load_registry
from cfde_atlas_etl.runlog import flow, retry
from cfde_atlas_etl.sources import drc
from cfde_atlas_etl.sources.reporter import search_all
from cfde_atlas_etl.staging import stage

logger = logging.getLogger(__name__)

SOURCE = "cfde_programs"
UA = {"User-Agent": "cfde-atlas-etl (github.com/seandavi/cfde-atlas-etl)"}
CENTERS_URL = "https://cfde.cloud/info/centers"
DRC_TSVS = {
    "drc_dccs": f"{drc.BASE_URL}/current_dccs.tsv",
    "drc_centers": f"{drc.BASE_URL}/current_centers.tsv",
}


def page_links(html: str, path: str) -> set[str]:
    """The <x> of every href="/<path>/<x>" (anchors dropped, %-decoded)."""
    return {
        unquote(m) for m in re.findall(rf'href="(?:https://cfde\.cloud)?/{path}/([^"#?]+)', html)
    }


def drift(listed: set[str], registry: set[str]) -> dict[str, list[str]]:
    return {"not_in_registry": sorted(listed - registry), "not_listed": sorted(registry - listed)}


@retry(3, 10)
async def get(client: httpx.AsyncClient, url: str) -> httpx.Response:
    r = await client.get(url)
    r.raise_for_status()
    return r


@retry(3, 15)
async def reporter_records(cores: list[str]) -> list[dict[str, Any]]:
    """Latest-fiscal-year parent record per core project."""
    best: dict[str, dict[str, Any]] = {}
    for r in await search_all("projects", {"project_nums": cores}):
        core = r.get("core_project_num")
        if not core or r.get("subproject_id"):
            continue
        if core not in best or (r.get("fiscal_year") or 0) > (best[core].get("fiscal_year") or 0):
            best[core] = r
    return [best[c] for c in sorted(best)]


@flow("cfde-programs")
async def cfde_programs() -> dict[str, int]:
    reg = load_registry()
    async with httpx.AsyncClient(timeout=60.0, follow_redirects=True, headers=UA) as client:
        dcc_page = (await get(client, reg.source)).text
        centers_page = (await get(client, CENTERS_URL)).text
        tsvs = {k: drc.parse_tsv((await get(client, u)).content) for k, u in DRC_TSVS.items()}
    checks = {
        "programs": drift(page_links(dcc_page, "info/dcc"), {p.drc for p in reg.programs}),
        "centers": drift(page_links(centers_page, "info/centers"), {c.drc for c in reg.centers}),
    }
    for what, d in checks.items():
        if d["not_in_registry"] or d["not_listed"]:
            logger.warning(
                "registry %s drift vs cfde.cloud (update cfde_programs.yaml): %s", what, d
            )
    cores = sorted(
        {g.core for p in reg.programs for g in p.grants} | {c.grant for c in reg.centers}
    )
    reporter = await reporter_records(cores)
    if missing := sorted(set(cores) - {r["core_project_num"] for r in reporter}):
        logger.warning("registry grants not in RePORTER: %s", missing)

    meta = {
        "registry": "src/cfde_atlas_etl/cfde_programs.yaml",
        "registry_checked": reg.checked.isoformat(),
        "pages": [reg.source, CENTERS_URL],
        "drc_tsvs": DRC_TSVS,
        "drift": checks,
        "grants_not_in_reporter": missing,
    }
    with stage(SOURCE, meta=meta) as run:
        run.write_ndjson("programs", [p.model_dump() for p in reg.programs])
        run.write_ndjson("centers", [c.model_dump() for c in reg.centers])
        for name, rows in tsvs.items():
            run.write_ndjson(name, rows)
        run.write_ndjson("reporter", reporter)
    return {f.split(".")[0]: n for f, n in run.files.items()}


if __name__ == "__main__":
    asyncio.run(cfde_programs())
