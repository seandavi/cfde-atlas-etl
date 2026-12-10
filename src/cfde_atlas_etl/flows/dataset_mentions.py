"""Flow: CFDE dataset identifier mentions in Europe PMC (#86).

1. For every pattern in mentions/registry.py, run its Europe PMC queries
   (resultType=core) and land the paper records + which query found them.
2. For open-access papers with a PMCID, fetch JATS full text (shared on-disk cache with the
   pubsearch evidence pass) and extract identifier mentions for the patterns
   whose queries found that paper.
3. Upsert one row per (paper, identifier) into raw.dataset_mentions.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import httpx

from cfde_atlas_etl.flows.pubsearch_evidence import CACHE_DIR
from cfde_atlas_etl.mentions.extract import Mention, extract
from cfde_atlas_etl.mentions.registry import BY_ID, PATTERNS
from cfde_atlas_etl.runlog import flow
from cfde_atlas_etl.sinks.dataset_mentions import upsert_hits, upsert_mentions, upsert_papers
from cfde_atlas_etl.sources.epmc import BASE_URL, search

logger = logging.getLogger(__name__)

CONCURRENCY = 10
PAGE_SIZE = 500


async def collect(
    client: httpx.AsyncClient, pattern_ids: list[str]
) -> tuple[dict[tuple[str, str], dict[str, Any]], list[tuple[str, str, str, str]]]:
    papers: dict[tuple[str, str], dict[str, Any]] = {}
    hits: list[tuple[str, str, str, str]] = []
    for pid in pattern_ids:
        for q in BY_ID[pid].queries:
            async for r in search(q, page_size=PAGE_SIZE, result_type="core", client=client):
                key = (r["source"], str(r["id"]))
                papers[key] = r
                hits.append((pid, q, *key))
    return papers, hits


async def fetch_xml(
    pmcid: str, client: httpx.AsyncClient, sem: asyncio.Semaphore
) -> tuple[str | None, bool]:
    """(xml_or_None, from_cache). One try, no retries: Europe PMC answers 404/500 for
    records it has no JATS for, and retrying those is slow."""
    path = CACHE_DIR / f"{pmcid}.xml"
    if path.exists() and path.stat().st_size:
        return path.read_text(), True
    async with sem:
        try:
            response = await client.get(f"{BASE_URL}/{pmcid}/fullTextXML")
        except httpx.TransportError:
            return None, False
    if response.status_code != 200 or not response.text.strip():
        return None, False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(response.text)
    return response.text, False


@flow("dataset-mentions")
async def dataset_mentions(
    patterns: list[str] | None = None, *, limit: int | None = None
) -> dict[str, int]:
    pattern_ids = patterns or [p.pattern_id for p in PATTERNS]

    async with httpx.AsyncClient(timeout=120.0) as client:
        papers, hits = await collect(client, pattern_ids)
        logger.info("%d Europe PMC records from %d query hits", len(papers), len(hits))
        await upsert_papers(list(papers.values()))
        await upsert_hits(hits)

        # pmcid -> (pmid, patterns that found it)
        by_pmcid: dict[str, tuple[str | None, set[str]]] = {}
        for pid, _q, source, epmc_id in hits:
            r = papers[(source, epmc_id)]
            # Europe PMC serves JATS for the open-access subset only; a run that tried every
            # PMCID (2026-12-08) got 2 of 764 non-OA records, after ~30 min of 500s.
            if r.get("pmcid") and r.get("isOpenAccess") == "Y":
                entry = by_pmcid.setdefault(r["pmcid"], (r.get("pmid"), set()))
                entry[1].add(pid)
        pmcids = sorted(by_pmcid)[:limit]
        logger.info("%d papers with a PMCID", len(pmcids))

        counts = dict.fromkeys(("fetched", "cached", "no_fulltext", "with_mentions"), 0)
        rows: list[tuple[str, str | None, Mention]] = []
        sem = asyncio.Semaphore(CONCURRENCY)

        async def one(pmcid: str) -> None:
            xml, cached = await fetch_xml(pmcid, client, sem)
            if xml is None:
                counts["no_fulltext"] += 1
                return
            counts["cached" if cached else "fetched"] += 1
            pmid, pids = by_pmcid[pmcid]
            try:
                found = extract(xml, [BY_ID[p] for p in sorted(pids)])
            except Exception as exc:  # malformed JATS
                logger.warning("%s: extraction failed: %s", pmcid, exc)
                return
            if found:
                counts["with_mentions"] += 1
            rows.extend((pmcid, pmid, m) for m in found)

        await asyncio.gather(*(one(p) for p in pmcids))

    counts["papers"] = len(papers)
    counts["mentions"] = await upsert_mentions(rows)
    logger.info("dataset_mentions done: %s", counts)
    return counts


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--pattern", action="append", choices=sorted(BY_ID), default=None)
    p.add_argument("--limit", type=int, default=None)
    a = p.parse_args()
    print(asyncio.run(dataset_mentions(a.pattern, limit=a.limit)))
