"""Flow: dbGaP approved requesters of CFDE programs' dbGaP studies -> staged files (#115).

dbGaP publishes, per study, a public list of approved data access requests (study page ->
"Download list of all approved requesters"). For every dbGaP study among the repository
datasets (#114, the latest `repo_datasets` staging run) this resolves the study's latest
version (study.cgi redirects to it), downloads the list, and matches each distinct
requester affiliation against ROR (reusing the previous run's matches):

    <DATA_DIR>/raw/dbgap_requesters/<YYYY-MM-DD>/studies.ndjson.gz      phs, version, url, rows
    <DATA_DIR>/raw/dbgap_requesters/<YYYY-MM-DD>/requests.ndjson.gz     one row per TSV row,
                                                                       columns as published
    <DATA_DIR>/raw/dbgap_requesters/<YYYY-MM-DD>/ror_matches.ndjson.gz  sources.ror.summarize rows

    uv run python -m cfde_atlas_etl.flows.dbgap_requesters
"""

from __future__ import annotations

import asyncio
import csv
import datetime as dt
import gzip
import html
import io
import json
import logging
import re
from typing import Any

import duckdb
import httpx

from cfde_atlas_etl import staging
from cfde_atlas_etl.runlog import flow, retry
from cfde_atlas_etl.sources.ror import match

logger = logging.getLogger(__name__)

SOURCE = "dbgap_requesters"
GAP = "https://www.ncbi.nlm.nih.gov/projects/gap/cgi-bin/"
PAUSE_S = 0.5  # ~2 requests/s to NCBI
ROR_CONCURRENCY, ROR_PAUSE_S = 4, 0.5  # as flows.ror_match
HEADER = "Requestor\t"
# NIH-style abbreviations in dbGaP affiliations ("UNIV OF ARKANSAS FOR MED SCIS"); ROR's
# matcher reads MED as an acronym (College Station Medical Center), so spell them out.
ABBREV = {
    "UNIV": "UNIVERSITY",
    "MED": "MEDICAL",
    "CTR": "CENTER",
    "CNTR": "CENTER",
    "HOSP": "HOSPITAL",
    "SCH": "SCHOOL",
    "SCI": "SCIENCE",
    "SCIS": "SCIENCES",
    "INST": "INSTITUTE",
    "RES": "RESEARCH",
    "FDN": "FOUNDATION",
    "HLTH": "HEALTH",
    "BR": "BRANCH",
    "COL": "COLLEGE",
    "LAB": "LABORATORY",
    "LABS": "LABORATORIES",
}
ABBREV_RE = re.compile(r"\b(" + "|".join(ABBREV) + r")\b", re.I)


def parse_tsv(text: str) -> list[dict[str, str]]:
    """Rows of an approved-requesters TSV, keyed by its header. Some files start with junk
    before the header ("Cloud Service AdministratorData steward"); rows end with a tab."""
    start = text.find(HEADER)
    if start < 0:
        return []
    reader = csv.DictReader(io.StringIO(text[start:]), delimiter="\t", quoting=csv.QUOTE_NONE)
    return [
        {k: (v or "").strip() for k, v in r.items() if k}
        for r in reader
        if any((v or "").strip() for k, v in r.items() if k)
    ]


def ror_query(affiliation: str) -> str:
    """The string sent to ROR: HTML entities decoded, NIH abbreviations spelled out."""
    return ABBREV_RE.sub(lambda m: ABBREV[m[1].upper()], html.unescape(affiliation))


@retry(3, 10)
async def get(client: httpx.AsyncClient, url: str) -> httpx.Response:
    r = await client.get(url)
    r.raise_for_status()
    await asyncio.sleep(PAUSE_S)
    return r


def studies() -> tuple[list[str], str]:
    run = staging.latest("repo_datasets")
    rows = duckdb.sql(
        f"SELECT DISTINCT accession FROM '{run}/datasets.parquet' "
        "WHERE accession_type = 'dbgap_study' ORDER BY 1"
    ).fetchall()
    return [r[0] for r in rows], str(run)


def cached_ror() -> dict[str, dict[str, Any]]:
    try:
        path = staging.latest(SOURCE) / "ror_matches.ndjson.gz"
    except FileNotFoundError:
        return {}
    with gzip.open(path, "rt", encoding="utf-8") as f:
        # a cached match is reused only if it was made with the same query string
        return {
            r["affiliation"]: r
            for r in map(json.loads, f)
            if r.get("query") == ror_query(r["affiliation"])
        }


async def ror_matches(client: httpx.AsyncClient, affiliations: set[str]) -> list[dict[str, Any]]:
    cache = cached_ror()
    todo = sorted(affiliations - cache.keys())
    logger.info("ROR: %d cached, %d to match", len(affiliations) - len(todo), len(todo))
    sem = asyncio.Semaphore(ROR_CONCURRENCY)

    async def one(a: str) -> dict[str, Any] | None:
        async with sem:
            try:
                q = ror_query(a)
                row = {**await match(client, q), "affiliation": a, "query": q}
            except httpx.HTTPError as exc:  # unmatched strings fall back to the heuristic
                logger.warning("ROR match failed for %r: %s", a, exc)
                return None
            await asyncio.sleep(ROR_PAUSE_S)
            return row

    new = [r for r in await asyncio.gather(*(one(a) for a in todo)) if r]
    return [cache[a] for a in sorted(affiliations & cache.keys())] + new


@flow("dbgap-requesters")
async def dbgap_requesters() -> dict[str, int]:
    phs_list, repo_run = studies()
    fetched_at = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
    study_rows: list[dict[str, Any]] = []
    requests: list[dict[str, Any]] = []
    async with httpx.AsyncClient(
        timeout=300, follow_redirects=True, headers={"User-Agent": "cfde-atlas-etl"}
    ) as client:
        for phs in phs_list:
            version = str((await get(client, f"{GAP}study.cgi?study_id={phs}")).url).split(
                "study_id="
            )[-1]
            url = f"{GAP}GetAuthorizedRequestDownload.cgi?study_id={version}"
            text = (await get(client, url)).content.decode("utf-8", "replace")
            rows = parse_tsv(text)
            study_rows.append(
                {
                    "phs": phs,
                    "version": version,
                    "url": url,
                    "rows": len(rows),
                    "header_offset": text.find(HEADER),
                    "fetched_at": fetched_at,
                }
            )
            requests += [{"phs": phs, "version": version, **r} for r in rows]
            logger.info("%s: %d requests", version, len(rows))
        ror = await ror_matches(client, {r["Affiliation"] for r in requests if r["Affiliation"]})
    meta = {
        "endpoints": [f"{GAP}study.cgi", f"{GAP}GetAuthorizedRequestDownload.cgi"],
        "studies_from": f"repo_datasets staging run {repo_run} (accession_type dbgap_study)",
        "ror": "https://api.ror.org/v2/organizations?affiliation=",
    }
    with staging.stage(SOURCE, meta=meta) as run:
        run.write_ndjson("studies", study_rows)
        run.write_ndjson("requests", requests)
        run.write_ndjson("ror_matches", ror)
    logger.info("dbGaP: %d requests over %d studies in %s", len(requests), len(phs_list), run.path)
    return {"studies": len(study_rows), "requests": len(requests), "ror_matches": len(ror)}


if __name__ == "__main__":
    print(asyncio.run(dbgap_requesters()))
