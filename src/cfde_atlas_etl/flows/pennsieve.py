"""Flow: SPARC / Pennsieve Discover dataset records, deposits and publication links (#99).

Files-first (#106): one staging run of source `pennsieve`:

    datasets.ndjson.gz      every public Pennsieve dataset, the full Discover JSON, plus
                            `sparc` (organizationName SPARC or SPARC Consortium)
    publications.ndjson.gz  externalPublications DOIs of SPARC datasets, as Europe PMC
                            resolves them (PMID or Europe PMC id, title, year)
    deposits.parquet        one row per SPARC dataset (the issue's analytics.sparc_deposits):
                            DOI, dates, organization, owner and contributors (ORCID),
                            publications by DataCite relationship type

    uv run python -m cfde_atlas_etl.flows.pennsieve
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import duckdb
import httpx

from cfde_atlas_etl import staging
from cfde_atlas_etl.flows.mw_studies import MACROS, resolve_publications
from cfde_atlas_etl.runlog import flow, retry

logger = logging.getLogger(__name__)

SOURCE = "pennsieve"
API = "https://api.pennsieve.io/discover/datasets"
PAGE = 100
SPARC_ORGS = ("SPARC", "SPARC Consortium")


@retry(3, 5)
async def page(client: httpx.AsyncClient, offset: int) -> dict[str, Any]:
    r = await client.get(API, params={"limit": PAGE, "offset": offset})
    r.raise_for_status()
    return r.json()


async def datasets(client: httpx.AsyncClient) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    total = 1
    while len(out) < total:
        p = await page(client, len(out))
        total = p["totalCount"]
        if not p["datasets"]:
            break
        out += p["datasets"]
    return out


DEPOSITS_SQL = """
WITH d AS (
    SELECT * FROM read_json('{dir}/datasets.ndjson.gz', format = 'newline_delimited',
                            maximum_depth = 1)
    WHERE sparc
),
pub AS (SELECT lower(id) AS doi, epmc_paper_id(pmid, source, epmc_id) AS paper_id
        FROM read_json('{dir}/publications.ndjson.gz', format = 'newline_delimited')),
links AS (
    SELECT d.id, x.p ->> 'relationshipType' AS rel, lower(x.p ->> 'doi') AS doi
    FROM d, LATERAL (SELECT unnest(CAST(d.externalPublications AS JSON[])) AS p) x
),
by_rel AS (
    SELECT l.id, l.rel, list_sort(list_distinct(list(l.doi))) AS dois,
           list_sort(list_distinct(list(pub.paper_id) FILTER (pub.paper_id IS NOT NULL))) AS papers
    FROM links l LEFT JOIN pub USING (doi)
    GROUP BY l.id, l.rel
)
SELECT d.id AS pennsieve_id,
       lower(d.doi) AS doi,
       d.name AS title,
       d.organizationName AS organization,
       d.version,
       TRY_CAST(d.firstPublishedAt AS TIMESTAMPTZ) AS first_published_at,
       TRY_CAST(d.versionPublishedAt AS TIMESTAMPTZ) AS version_published_at,
       year(TRY_CAST(d.firstPublishedAt AS TIMESTAMPTZ)) AS first_published_year,
       d.license,
       d.ownerFirstName || ' ' || d.ownerLastName AS owner,
       d.ownerOrcid AS owner_orcid,
       json_array_length(d.contributors) AS n_contributors,
       len(list_filter(CAST(d.contributors AS JSON[]), c -> json_extract_string(c, 'orcid') IS NOT NULL))
           AS n_contributors_orcid,
       d.sponsorship IS NOT NULL AS nih_sparc_sponsorship,
       d.size AS size_bytes,
       d.fileCount AS file_count,
       COALESCE((SELECT map_from_entries(list({{k: rel, v: dois}}))
                 FROM by_rel WHERE by_rel.id = d.id), MAP {{}}) AS publication_dois,
       COALESCE((SELECT papers FROM by_rel WHERE by_rel.id = d.id AND rel = 'IsDescribedBy'), [])
           AS described_by_papers
FROM d
"""


@flow("pennsieve")
async def pennsieve() -> dict[str, int]:
    async with httpx.AsyncClient(timeout=120.0) as client:
        records = await datasets(client)
        for r in records:
            r["sparc"] = r.get("organizationName") in SPARC_ORGS
        dois = {
            p["doi"]
            for r in records
            if r["sparc"]
            for p in r.get("externalPublications") or []
            if p.get("doi")
        }
        pubs = await resolve_publications(SOURCE, {"doi": dois}, client)
    logger.info(
        "%d datasets (%d SPARC), %d of %d linked DOIs in Europe PMC",
        len(records),
        sum(r["sparc"] for r in records),
        len(pubs),
        len(dois),
    )
    with staging.stage(SOURCE, meta={"endpoint": API}) as run:
        run.write_ndjson("datasets", records)
        run.write_ndjson("publications", pubs)
        con = duckdb.connect()
        con.execute(MACROS.read_text())
        run.write_parquet("deposits", con, DEPOSITS_SQL.format(dir=run.path))
    return {f.split(".")[0]: n for f, n in run.files.items()}


if __name__ == "__main__":
    print(asyncio.run(pennsieve()))
