"""Top-level orchestration: every flow in dependency order.

Dep graph:

    opportunities -> projects -> publications -> journals
                          \\                  \\
                           \\                   -> citing_publications -> citing_grants
                            -> github
                            -> ga (manual crosswalk)
    drc (independent)

Concurrent branches:
- After projects lands: publications, github launch in parallel.
- After publications lands: journals, citing_publications launch in parallel.
- citing_grants waits on citing_publications.
- ga + drc are entirely independent and run concurrently with the main chain.

A leaf flow failure is logged but does not abort the run — load_all returns
a per-flow status dict so the operator can see what succeeded.
"""

from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import Awaitable, Callable
from functools import partial
from typing import Any

from cfde_atlas_etl.flows.c2m2 import load_c2m2
from cfde_atlas_etl.flows.cfde_programs import cfde_programs
from cfde_atlas_etl.flows.citing_grant_details import load_citing_grant_details
from cfde_atlas_etl.flows.citing_grants import load_citing_grants
from cfde_atlas_etl.flows.citing_publications import load_citing_publications
from cfde_atlas_etl.flows.dataset_mentions import dataset_mentions
from cfde_atlas_etl.flows.dbgap_requesters import dbgap_requesters
from cfde_atlas_etl.flows.dcc_deposits import dcc_deposits
from cfde_atlas_etl.flows.drc import load_drc
from cfde_atlas_etl.flows.drc_links import drc_links
from cfde_atlas_etl.flows.fourdn import fourdn
from cfde_atlas_etl.flows.ga import load_ga
from cfde_atlas_etl.flows.github import load_github
from cfde_atlas_etl.flows.graph_files import graph_files
from cfde_atlas_etl.flows.journals import load_journals
from cfde_atlas_etl.flows.mw_studies import mw_studies
from cfde_atlas_etl.flows.opportunities import load_opportunities
from cfde_atlas_etl.flows.pennsieve import pennsieve
from cfde_atlas_etl.flows.portal_publications import portal_publications
from cfde_atlas_etl.flows.projects import load_projects
from cfde_atlas_etl.flows.publications import load_publications
from cfde_atlas_etl.flows.pubsearch_evidence import pubsearch_evidence
from cfde_atlas_etl.flows.pubsearch_run import pubsearch_run
from cfde_atlas_etl.flows.refresh_inventory import refresh_inventory
from cfde_atlas_etl.flows.reuse_classifier import reuse_classifier
from cfde_atlas_etl.flows.ror_match import ror_match
from cfde_atlas_etl.flows.tool_papers import tool_papers
from cfde_atlas_etl.runlog import flow

logger = logging.getLogger(__name__)


async def _safe(name: str, awaitable: Callable[[], Awaitable[Any]]) -> tuple[str, Any | Exception]:
    try:
        return name, await awaitable()
    except Exception as exc:
        logger.exception("Subflow %s failed: %s", name, exc)
        return name, exc


@flow("load-all")
async def load_all() -> dict[str, Any]:
    """Run every source flow in dep order with safe per-flow isolation."""
    results: dict[str, Any] = {}

    # Independent branches start immediately.
    drc_task = asyncio.create_task(_safe("drc", load_drc))
    ga_task = asyncio.create_task(_safe("ga", load_ga))
    # c2m2 depends on drc (needs raw.drc_file populated). Schedule it after drc completes.

    # Main dependency chain.
    name, opps = await _safe("opportunities", load_opportunities)
    results[name] = opps
    if isinstance(opps, Exception):
        logger.warning("opportunities failed — skipping projects/publications/journals chain")
    else:
        name, proj = await _safe("projects", load_projects)
        results[name] = proj
        if isinstance(proj, Exception):
            logger.warning("projects failed — skipping publications/journals/github chain")
        else:
            # publications and github can run concurrently once projects is in.
            pubs_task = asyncio.create_task(_safe("publications", load_publications))
            github_task = asyncio.create_task(_safe("github", load_github))

            name, pubs = await pubs_task
            results[name] = pubs

            if isinstance(pubs, Exception):
                logger.warning("publications failed — skipping journals + citing chain")
            else:
                # journals + citing_publications fan out post-publications.
                journals_task = asyncio.create_task(_safe("journals", load_journals))
                citing_pubs_task = asyncio.create_task(
                    _safe("citing_publications", load_citing_publications)
                )

                name, citing_pubs = await citing_pubs_task
                results[name] = citing_pubs

                if isinstance(citing_pubs, Exception):
                    logger.warning("citing_publications failed — skipping citing_grants chain")
                else:
                    name, cg = await _safe("citing_grants", load_citing_grants)
                    results[name] = cg
                    if isinstance(cg, Exception):
                        logger.warning("citing_grants failed — skipping citing_grant_details")
                    else:
                        name, cgd = await _safe("citing_grant_details", load_citing_grant_details)
                        results[name] = cgd

                name, j = await journals_task
                results[name] = j

            name, gh = await github_task
            results[name] = gh

    name, drc = await drc_task
    results[name] = drc
    name, ga = await ga_task
    results[name] = ga

    # c2m2 needs raw.drc_file populated — chain it after drc finishes.
    if isinstance(drc, Exception):
        logger.warning("drc failed — skipping c2m2 ingest")
    else:
        name, c2m2 = await _safe("c2m2", load_c2m2)
        results[name] = c2m2
        # Do the registered file and code URLs resolve? (#155)
        name, links = await _safe("drc_links", drc_links)
        results[name] = links

    # Papers that name CFDE tools, from the weekly lake stage (#153).
    name, tools = await _safe("tool_papers", tool_papers)
    results[name] = tools

    # Opt-in: PUBSEARCH_PROGRAMS=cfde,kf runs the Europe PMC search per program (#58).
    for program in filter(None, os.environ.get("PUBSEARCH_PROGRAMS", "").split(",")):
        name, ps = await _safe(f"pubsearch_{program}", partial(pubsearch_run, program))
        results[name] = ps
        if isinstance(ps, dict) and ps.get("run_id"):
            name, ev = await _safe(
                f"pubsearch_evidence_{program}", partial(pubsearch_evidence, ps["run_id"])
            )
            results[name] = ev

    # Dataset identifier mentions in Europe PMC (#86), then the graph rebuild (#87),
    # which reads everything above.
    name, dm = await _safe("dataset_mentions", dataset_mentions)
    results[name] = dm
    # 4DN experiment sets -> staged files the graph build reads (#117).
    name, fdn = await _safe("fourdn", fourdn)
    results[name] = fdn
    # HuBMAP / SenNet entities, DCC DataCite DOIs, exRNA analyses -> staged files (#118).
    name, dcc = await _safe("dcc_deposits", dcc_deposits)
    results[name] = dcc
    # dbGaP approved requesters of the repository datasets' dbGaP studies -> staged (#115).
    name, dbg = await _safe("dbgap_requesters", dbgap_requesters)
    results[name] = dbg
    # Metabolomics Workbench studies and SPARC/Pennsieve datasets -> staged files (#98, #99).
    for name, deposit_flow in (("mw_studies", mw_studies), ("pennsieve", pennsieve)):
        results[name] = (await _safe(name, deposit_flow))[1]
    # Portal-curated publication lists (IMPC, LINCS, Workbench, HuBMAP, Kids First) (#116).
    name, ppub = await _safe("portal_publications", portal_publications)
    results[name] = ppub
    # CFDE program/center registry vs cfde.cloud (warns on drift) -> staged files (#130).
    name, reg = await _safe("cfde_programs", cfde_programs)
    results[name] = reg
    # ROR matching reads graph.v_* (live views), so it can run before the rebuild (#89).
    name, ror = await _safe("ror_match", ror_match)
    results[name] = ror
    # The graph as parquet files (GRAPH_OUT_DIR); the reuse classifier labels this build's
    # mention pairs (cached by input, so only new pairs cost anything, #136); then the final
    # build, typed graph.n_* / graph.e_* tables and the graph.nodes / graph.edges views.
    # A failed classifier leaves its last staged run in place and the build reads that.
    name, pre = await _safe("graph_files_pre", partial(graph_files, load=False))
    results[name] = pre
    if not isinstance(pre, Exception):
        name, rcl = await _safe("reuse_classifier", reuse_classifier)
        results[name] = rcl
    name, gf = await _safe("graph_files", graph_files)
    results[name] = gf

    # Inventory + README regen always run last so they reflect whatever did land.
    name, inv = await _safe("data_inventory", refresh_inventory)
    results[name] = inv
    try:
        from cfde_atlas_etl.scripts.regen_readme_stats import main as regen_readme

        await regen_readme()
        logger.info("README stats block regenerated")
    except Exception as exc:
        logger.warning("README regen failed: %s", exc)

    summary = {
        k: ("ok" if not isinstance(v, Exception) else f"failed: {type(v).__name__}")
        for k, v in results.items()
    }
    logger.info("load_all complete. status: %s", summary)
    return results


if __name__ == "__main__":
    asyncio.run(load_all())
