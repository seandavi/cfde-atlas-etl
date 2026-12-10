"""Flow: Metabolomics Workbench study records, the complete MW deposit record (#98).

Files-first (#106): one staging run of source `metabolomics_workbench`:

    studies.ndjson.gz       one per public study: the REST summary, the mwTab header (verbatim
                            in `header`, parsed in `fields`) and the ids found in it
    project_dois.ndjson.gz  DataCite DOIs under 10.21228; the title names the project (PR) or
                            study (ST) the DOI identifies
    publications.ndjson.gz  publication DOIs / PMIDs / PMCIDs from the header (PR:PUBLICATIONS,
                            ST:PUBLICATIONS, PR:PUBLICATION_DOI, PR:DOI), as Europe PMC
                            resolves them (PMID or Europe PMC id, title, year)
    ror.ndjson.gz           PR:/ST:INSTITUTE strings matched to ROR (sources.ror.match)
    deposits.parquet        one row per study (the issue's analytics.mw_deposits): project,
                            project and study DOIs, institute (ROR, country), funder class, NIH core projects,
                            year, publications

Weekly and polite: mwTab headers are re-fetched only for new studies or when version,
revision_no or release_date changed (else the previous run's header is reused); ROR and
Europe PMC results found before are reused too.

    uv run python -m cfde_atlas_etl.flows.mw_studies [--limit N]
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any

import duckdb
import httpx

from cfde_atlas_etl import staging
from cfde_atlas_etl.runlog import flow
from cfde_atlas_etl.sources import epmc, ror
from cfde_atlas_etl.sources import metabolomics_workbench as mw

logger = logging.getLogger(__name__)

SOURCE = "metabolomics_workbench"
CONCURRENCY = 4
DATACITE = "https://api.datacite.org/dois"
SAME_IF = ("version", "revision_no", "release_date")
# header fields kept as columns (all of them stay in `fields`)
PROMOTED = {
    "project_title": "PR:PROJECT_TITLE",
    "institute": "PR:INSTITUTE",
    "study_institute": "ST:INSTITUTE",
    "contact_last_name": "PR:LAST_NAME",
    "contact_first_name": "PR:FIRST_NAME",
    "funding_source": "PR:FUNDING_SOURCE",
    "project_publications": "PR:PUBLICATIONS",
    "study_publications": "ST:PUBLICATIONS",
    "publication_doi": "PR:PUBLICATION_DOI",
}
PUBLICATION_FIELDS = ("PR:PUBLICATIONS", "ST:PUBLICATIONS", "PR:PUBLICATION_DOI", "PR:DOI")
MACROS = Path(__file__).resolve().parents[3] / "sql" / "graph_build" / "_macros.sql"


async def fetch_headers(
    client: httpx.AsyncClient, studies: list[dict[str, Any]], cached: dict[str, dict[str, Any]]
) -> tuple[list[dict[str, Any]], int]:
    sem = asyncio.Semaphore(CONCURRENCY)
    fetched = 0

    async def one(s: dict[str, Any]) -> dict[str, Any]:
        nonlocal fetched
        old = cached.get(s["study_id"])
        if old and all(old["summary"].get(k) == s.get(k) for k in SAME_IF) and old["header"]:
            header = old["header"]
        else:
            async with sem:
                try:
                    header = await mw.mwtab_header(client, s["study_id"])
                    fetched += 1
                except httpx.HTTPError as exc:  # keep the study, without header fields
                    logger.warning("mwTab %s failed: %s", s["study_id"], exc)
                    header = old["header"] if old else ""
        fields = mw.parse_header(header)
        # PR:DOI is mostly the project's own 10.21228 DOI (dropped), sometimes the paper's
        pubs = " ".join(fields.get(k, "") for k in PUBLICATION_FIELDS)
        return {
            "study_id": s["study_id"],
            "project_id": fields.get("PROJECT_ID"),
            "summary": s,
            **{col: fields.get(key) for col, key in PROMOTED.items()},
            "fields": fields,
            "publication_ids": mw.extract_ids(pubs),
            "grant_ids": mw.extract_ids(fields.get("PR:FUNDING_SOURCE"))["grants"],
            "header": header,
        }

    return list(await asyncio.gather(*(one(s) for s in studies))), fetched


async def project_dois(client: httpx.AsyncClient) -> list[dict[str, Any]]:
    """Every 10.21228 DOI with its landing URL (the URL names the project or study)."""
    out: list[dict[str, Any]] = []
    url: str | None = f"{DATACITE}?prefix=10.21228&page[size]=1000&page[cursor]=1"
    while url:
        r = await client.get(url)
        r.raise_for_status()
        payload = r.json()
        for d in payload["data"]:
            a = d["attributes"]
            titles = a.get("titles") or [{}]
            out.append(
                {
                    "doi": a["doi"].lower(),
                    "title": titles[0].get("title"),
                    "url": a.get("url"),
                    "created": a.get("created"),
                    "state": a.get("state"),
                }
            )
        url = payload.get("links", {}).get("next")
    return out


async def resolve_publications(
    source: str, wanted: dict[str, set[str]], client: httpx.AsyncClient
) -> list[dict[str, Any]]:
    """Europe PMC records for publication ids {kind: ids}, reusing the previous run's hits."""
    cached = {(r["id_type"], r["id"].lower()): r for r in staging.previous(source, "publications")}
    out = [
        cached[(k, i.lower())] for k, ids in wanted.items() for i in ids if (k, i.lower()) in cached
    ]
    for kind, ids in wanted.items():
        todo = sorted(i for i in ids if (kind, i.lower()) not in cached)
        if todo:
            got = await epmc.resolve_ids(kind, todo, client=client)
            logger.info("Europe PMC: %d of %d %ss resolved", len(got), len(todo), kind)
            out += got
    return out


async def match_institutes(names: set[str], client: httpx.AsyncClient) -> list[dict[str, Any]]:
    cached = {r["affiliation"]: r for r in staging.previous(SOURCE, "ror")}
    out = [cached[n] for n in names if n in cached]
    sem = asyncio.Semaphore(CONCURRENCY)

    async def one(name: str) -> dict[str, Any] | None:
        async with sem:
            try:
                return await ror.match(client, name)
            except httpx.HTTPError as exc:
                logger.warning("ROR match failed for %r: %s", name[:80], exc)
                return None

    todo = sorted(n for n in names if n not in cached)
    out += [r for r in await asyncio.gather(*(one(n) for n in todo)) if r]
    return out


DEPOSITS_SQL = """
WITH s AS (
    SELECT * EXCLUDE (fields, header)
    FROM read_json('{dir}/studies.ndjson.gz', format = 'newline_delimited')
),
inst AS (SELECT affiliation, ror_id, ror_name, country
         FROM read_json('{dir}/ror.ndjson.gz', format = 'newline_delimited') WHERE chosen),
-- DOIs name a project or a study in their title. A project can have both 10.21228/M8XXXX
-- (the form papers cite) and the alias 10.21228/m8_prNNNNNN: prefer the first.
doi AS (SELECT title AS id, arg_min(doi, (contains(doi, '_pr'), doi)) AS doi
        FROM read_json('{dir}/project_dois.ndjson.gz', format = 'newline_delimited')
        WHERE regexp_matches(title, '^(PR|ST)\\d+$') GROUP BY 1),
pub AS (SELECT id_type, lower(id) AS id, epmc_paper_id(pmid, source, epmc_id) AS paper_id
        FROM read_json('{dir}/publications.ndjson.gz', format = 'newline_delimited')),
grants AS (SELECT study_id, list_sort(list_distinct(list(core_project(g)))) AS cores
           FROM (SELECT study_id, unnest(grant_ids) AS g FROM s)
           WHERE core_project(g) IS NOT NULL GROUP BY study_id),
papers AS (SELECT s.study_id, list_sort(list_distinct(list(pub.paper_id))) AS papers
           FROM s, LATERAL (SELECT unnest(flatten([
                   list_transform(s.publication_ids.dois, x -> {{t: 'doi', i: x}}),
                   list_transform(s.publication_ids.pmids, x -> {{t: 'pmid', i: x}}),
                   list_transform(s.publication_ids.pmcids, x -> {{t: 'pmcid', i: lower(x)}})]))
                   AS p) x
           JOIN pub ON pub.id_type = x.p.t AND pub.id = x.p.i
           GROUP BY s.study_id)
SELECT s.study_id,
       s.project_id,
       doi.doi AS project_doi,
       sdoi.doi AS study_doi,
       s.project_title,
       s.summary.study_title AS title,
       s.summary.species AS species,
       s.summary.analysis_type AS analysis_type,
       TRY_CAST(s.summary.number_of_samples AS INT) AS number_of_samples,
       TRY_CAST(s.summary.submission_date AS DATE) AS submission_date,
       TRY_CAST(s.summary.release_date AS DATE) AS release_date,
       year(TRY_CAST(s.summary.release_date AS DATE)) AS release_year,
       s.summary.license AS license,
       COALESCE(s.institute, s.summary.institute) AS institute,
       inst.ror_id,
       inst.ror_name,
       inst.country,
       s.contact_last_name,
       s.contact_first_name,
       s.funding_source,
       COALESCE(grants.cores, []) AS nih_core_projects,
       list_sort(list_distinct(list_transform(COALESCE(grants.cores, []), c -> substr(c, 4, 2))))
           AS nih_ics,
       -- ponytail: keyword split, not a funder registry lookup (FundRef) if precision matters
       CASE WHEN len(grants.cores) > 0 THEN 'nih'
            WHEN regexp_matches(s.funding_source,
                     '\\b(NIH|National Institutes? of Health|NCI|NHLBI|NIDDK|NIEHS|NIGMS|NIA|NIAID|NICHD|NIMH|NIDA|NIAAA|NINDS|NCATS|NHGRI)\\b')
                 THEN 'nih_no_award_id'
            WHEN regexp_matches(coalesce(s.funding_source, ''),
                     '^\\s*(none|n/?a|not applicable|-)?\\s*\\.?\\s*$', 'i') THEN 'none_stated'
            ELSE 'other' END AS funder_class,
       s.project_publications,
       s.study_publications,
       s.publication_doi,
       COALESCE(papers.papers, []) AS papers
FROM s
LEFT JOIN doi ON doi.id = s.project_id
LEFT JOIN doi sdoi ON sdoi.id = s.study_id
LEFT JOIN inst ON inst.affiliation = COALESCE(s.institute, s.summary.institute)
LEFT JOIN grants USING (study_id)
LEFT JOIN papers USING (study_id)
"""


@flow("mw-studies")
async def mw_studies(limit: int | None = None) -> dict[str, int]:
    cached = {r["study_id"]: r for r in staging.previous(SOURCE, "studies")}
    async with httpx.AsyncClient(timeout=120.0) as client:
        summary = sorted(await mw.summary(client), key=lambda s: s["study_id"])[:limit]
        studies, fetched = await fetch_headers(client, summary, cached)
        logger.info("%d studies, %d mwTab headers fetched", len(studies), fetched)
        dois = await project_dois(client)
        wanted: dict[str, set[str]] = {"doi": set(), "pmid": set(), "pmcid": set()}
        for s in studies:
            for kind in wanted:
                wanted[kind] |= set(s["publication_ids"][f"{kind}s"])
        pubs = await resolve_publications(SOURCE, wanted, client)
        names = {s["institute"] or s["summary"].get("institute") for s in studies} - {None, ""}
        rors = await match_institutes(names, client)

    meta = {
        "endpoints": [f"{mw.BASE_URL}/study/study_id/ST/summary", f"{DATACITE}?prefix=10.21228"],
        "mwtab_fetched": fetched,
        "limit": limit,
    }
    with staging.stage(SOURCE, meta=meta) as run:
        run.write_ndjson("studies", studies)
        run.write_ndjson("project_dois", dois)
        run.write_ndjson("publications", pubs)
        run.write_ndjson("ror", rors)
        con = duckdb.connect()
        con.execute(MACROS.read_text())
        run.write_parquet("deposits", con, DEPOSITS_SQL.format(dir=run.path))
    return {f.split(".")[0]: n for f, n in run.files.items()}


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--limit", type=int, default=None, help="first N studies (testing)")
    a = p.parse_args()
    print(asyncio.run(mw_studies(a.limit)))
