"""Flow: users (and depositors) of Common Fund program data, by funding institute (#95).

Per program in program_users/programs.yaml:

1. Run its Europe PMC Methods queries (2023-2026, no preprints, resultType=core); land the
   records in raw.epmc_papers and the query hits in raw.program_user_hits.
2. Parse each paper's NIH awards from its grantsList, and add RePORTER publication links
   (raw.paper_nih_grants). A paper with any NIH award is NIH-funded.
3. Look up the program's own grants in RePORTER (raw.program_team_grants).
4. Read open-access JATS full text (shared on-disk cache), find the sentences naming the
   program and label the (paper, program) with program_users/label.py (heuristic-v1).
   Programs with ``fulltext: nih_funded`` read NIH-funded papers only, and
   ``fulltext_sample: N`` reads a fixed random N of them (GTEx).
5. Look up FY2023-2026 RePORTER awards for every core project the program's NIH-funded
   papers acknowledge (raw.reporter_grant_fy_projects).

The analytics views in migration 0041 turn this into users, grants and dollars by
institute, and deposits. See docs/program-users.md.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import httpx

from cfde_atlas_etl.flows.dataset_mentions import fetch_xml
from cfde_atlas_etl.program_users.grants import (
    IC_CODES,
    core_project,
    mechanism_class,
    paper_id,
    record_grants,
)
from cfde_atlas_etl.program_users.label import find_mentions, label_v1, mentions_in_sections
from cfde_atlas_etl.program_users.lake import load_passages
from cfde_atlas_etl.program_users.programs import Program, load_programs
from cfde_atlas_etl.runlog import flow
from cfde_atlas_etl.sinks.dataset_mentions import upsert_papers
from cfde_atlas_etl.sinks.program_users import (
    fetch_all,
    replace_hits,
    replace_team_grants,
    upsert_fy_projects,
    upsert_paper_grants,
    upsert_program,
    upsert_users,
    user_row,
)
from cfde_atlas_etl.sources.epmc import search
from cfde_atlas_etl.sources.reporter import search_all as reporter_search_all

logger = logging.getLogger(__name__)

CONCURRENCY = 10
PAGE_SIZE = 500
PMID_CHUNK = 1000
CORE_CHUNK = 200
FISCAL_YEARS = list(range(2023, 2027))
FY_FIELDS = [
    "ProjectNum",
    "CoreProjectNum",
    "FiscalYear",
    "AwardAmount",
    "AgencyIcAdmin",
    "ActivityCode",
    "SubprojectId",
    "ProjectTitle",
    "Organization",
]
TEAM_FIELDS = ["ProjectNum", "CoreProjectNum", "ProjectTitle", "AgencyIcFundings"]
_SUPPLEMENT = re.compile(r"(?i)supplement")


# ---------------------------------------------------------------- pure helpers


def sample_rank(program: str, pid: str) -> str:
    """Stable pseudo-random order for a program's full-text sample."""
    return hashlib.sha1(f"{program}:{pid}".encode()).hexdigest()


def fulltext_selection(
    program: Program,
    records: dict[str, dict[str, Any]],
    nih_funded: set[str],
    cfde_papers: set[str],
    lake_pmcids: set[str] | None = None,
) -> tuple[set[str], set[str]]:
    """(paper ids to read, paper ids left out of a full-text sample).

    Readable: open-access records with a PMCID (Europe PMC serves their JATS), plus any
    record whose PMCID is in `lake_pmcids` (exported PMC passages). ``fulltext: nih_funded``
    keeps NIH-funded papers; ``fulltext_sample: N`` keeps a fixed random N of the
    NIH-funded, non-CFDE ones.
    """
    lake = lake_pmcids or set()
    readable = {
        pid
        for pid, r in records.items()
        if r.get("pmcid") and (r.get("isOpenAccess") == "Y" or r["pmcid"] in lake)
    }
    chosen = readable
    if program.fulltext == "nih_funded" or program.fulltext_sample:
        chosen = readable & nih_funded
    if not program.fulltext_sample:
        return chosen, set()
    pool = sorted(chosen - cfde_papers, key=lambda pid: sample_rank(program.id, pid))
    return set(pool[: program.fulltext_sample]), set(pool[program.fulltext_sample :])


def team_grant_rows(
    reporter_records: Iterable[dict[str, Any]], cfde_cores: set[str]
) -> list[dict[str, object]]:
    """A program's own grants from a RePORTER title/abstract search.

    A record counts when OD (the Common Fund) funds it, its title does not describe a
    supplement, and its core project is not a CFDE award.
    """
    out: dict[str, dict[str, object]] = {}
    for r in reporter_records:
        core = r.get("core_project_num")
        title = r.get("project_title") or ""
        if not core or core in cfde_cores or _SUPPLEMENT.search(title):
            continue
        funders = {
            f.get("abbreviation") or f.get("code") for f in r.get("agency_ic_fundings") or []
        }
        if "OD" not in funders:
            continue
        out.setdefault(
            core, {"core_project_number": core, "project_title": title, "via": "reporter_search"}
        )
    return list(out.values())


def reporter_link_row(pid: str, pmid: str, core: str) -> dict[str, object] | None:
    """raw.paper_nih_grants row for a RePORTER publication link (core project number)."""
    parsed = core_project(core)
    if parsed is None or parsed[2] not in IC_CODES:
        return None
    number, activity, ic_code = parsed
    return {
        "paper_id": pid,
        "grant_key": number,
        "via": "reporter",
        "pmid": pmid,
        "core_project_number": number,
        "activity_code": activity,
        "ic_code": ic_code,
        "ic": "Intramural" if activity.startswith("Z") else IC_CODES[ic_code],
        "mechanism_class": mechanism_class(activity, ic_code),
        "grant_id": core,
        "agency": None,
    }


def epmc_grant_rows(pid: str, record: dict[str, Any]) -> list[dict[str, object]]:
    return [
        {
            "paper_id": pid,
            "grant_key": g.grant_key,
            "via": "epmc",
            "pmid": record.get("pmid"),
            "core_project_number": g.core_project_number,
            "activity_code": g.activity_code,
            "ic_code": g.ic_code,
            "ic": g.ic,
            "mechanism_class": g.mechanism_class,
            "grant_id": grant_id,
            "agency": agency,
        }
        for g, grant_id, agency in record_grants(record)
    ]


# ---------------------------------------------------------------- I/O steps


async def search_program(
    program: Program, client: httpx.AsyncClient, limit: int | None
) -> tuple[dict[str, dict[str, Any]], list[tuple[str, str, str]]]:
    """(records by paper id, hits as (query, source, epmc_id))."""
    records: dict[str, dict[str, Any]] = {}
    hits: list[tuple[str, str, str]] = []
    for q in program.rendered_queries():
        async for r in search(q, page_size=PAGE_SIZE, result_type="core", client=client):
            pid = paper_id(r)
            # Keep the MEDLINE record when a paper is in Europe PMC twice.
            if pid not in records or r["source"] == "MED":
                records[pid] = r
            hits.append((q, r["source"], str(r["id"])))
            if limit and len(records) >= limit:
                break
    return records, hits


async def reporter_links(pmid_to_pid: dict[str, str]) -> list[dict[str, object]]:
    pmids = sorted(pmid_to_pid, key=int)
    rows: list[dict[str, object]] = []
    for i in range(0, len(pmids), PMID_CHUNK):
        chunk = [int(p) for p in pmids[i : i + PMID_CHUNK]]
        for r in await reporter_search_all("publications", {"pmids": chunk}):
            pmid, core = str(r.get("pmid")), r.get("coreproject")
            if pmid in pmid_to_pid and core:
                row = reporter_link_row(pmid_to_pid[pmid], pmid, core)
                if row:
                    rows.append(row)
    return rows


async def team_grants(program: Program, cfde_cores: set[str]) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    team = program.team
    if team.reporter_text:
        criteria: dict[str, Any] = {
            "advanced_text_search": {
                "operator": "advanced",
                "search_field": team.fields,
                "search_text": team.reporter_text,
            }
        }
        if team.activity_codes:
            criteria["activity_codes"] = team.activity_codes
        found = await reporter_search_all("projects", criteria, include_fields=TEAM_FIELDS)
        rows = team_grant_rows(found, cfde_cores)
    have = {r["core_project_number"] for r in rows}
    rows += [
        {"core_project_number": c, "project_title": None, "via": "curated"}
        for c in team.core_projects
        if c not in have
    ]
    return rows


async def fy_projects(cores: list[str]) -> int:
    """FY2023-2026 parent records (no subprojects) for `cores`; returns rows written."""
    written = 0
    for i in range(0, len(cores), CORE_CHUNK):
        found = await reporter_search_all(
            "projects",
            {"project_nums": cores[i : i + CORE_CHUNK], "fiscal_years": FISCAL_YEARS},
            include_fields=FY_FIELDS,
        )
        parents = [r for r in found if not r.get("subproject_id") and r.get("project_num")]
        written += await upsert_fy_projects(parents)
    return written


async def deposit_paper_grants(pmcids: set[str], known: set[str]) -> int:
    """Parse the NIH grants of raw.dataset_mentions deposit papers the queries did not find,
    so analytics.program_deposits can tell depositors with and without NIH funding apart.
    Returns how many such papers there were."""
    if not pmcids:
        return 0
    rows = await fetch_all(
        "SELECT DISTINCT ON (pmcid) record FROM raw.epmc_papers WHERE pmcid = ANY(%(pmcids)s) "
        "ORDER BY pmcid, source = 'MED' DESC",
        {"pmcids": sorted(pmcids)},
    )
    records = {paper_id(r[0]): r[0] for r in rows}
    records = {pid: r for pid, r in records.items() if pid not in known}
    grant_rows = [row for pid, r in records.items() for row in epmc_grant_rows(pid, r)]
    grant_rows += await reporter_links(
        {str(r["pmid"]): pid for pid, r in records.items() if r.get("pmid")}
    )
    await upsert_paper_grants(grant_rows)
    return len(records)


async def run_program(
    program: Program,
    client: httpx.AsyncClient,
    *,
    cfde_cores: set[str],
    cfde_pmids: set[str],
    limit: int | None,
    passages: dict[str, dict[str, str]] | None = None,
) -> dict[str, int]:
    """One program end to end. `passages` (pmcid -> sections, from the PMC lake) are read
    instead of fetching those papers' JATS from Europe PMC."""
    passages = passages or {}
    records, hits = await search_program(program, client, limit)
    logger.info("%s: %d papers from %d query hits", program.id, len(records), len(hits))
    await upsert_program(
        {
            "program": program.id,
            "name": program.name,
            "resource": program.resource,
            "queries": program.rendered_queries(),
            "fulltext": program.fulltext
            + (f" (sample {program.fulltext_sample})" if program.fulltext_sample else ""),
        }
    )
    await upsert_papers(list(records.values()))
    await replace_hits(program.id, hits)

    # NIH grants: Europe PMC grantsList + RePORTER publication links.
    grant_rows = [row for pid, r in records.items() for row in epmc_grant_rows(pid, r)]
    pmid_to_pid = {str(r["pmid"]): pid for pid, r in records.items() if r.get("pmid")}
    grant_rows += await reporter_links(pmid_to_pid)
    await upsert_paper_grants(grant_rows)
    nih_funded = {str(g["paper_id"]) for g in grant_rows}
    cores_by_paper: dict[str, set[str]] = {}
    for g in grant_rows:
        if g["core_project_number"]:
            cores_by_paper.setdefault(str(g["paper_id"]), set()).add(str(g["core_project_number"]))
    cfde_papers = {
        pid
        for pid in records
        if cores_by_paper.get(pid, set()) & cfde_cores
        or str(records[pid].get("pmid")) in cfde_pmids
    }

    team = await team_grants(program, cfde_cores)
    await replace_team_grants(program.id, team)
    team_cores = {str(t["core_project_number"]) for t in team}

    deposit_pmcids: set[str] = set()
    if program.resource:
        rows = await fetch_all(
            "SELECT DISTINCT pmcid FROM raw.dataset_mentions "
            "WHERE resource = %(resource)s AND relation = 'deposit'",
            {"resource": program.resource},
        )
        deposit_pmcids = {r[0] for r in rows}
        counts_deposit = await deposit_paper_grants(deposit_pmcids, set(records))
        logger.info(
            "%s: NIH grants of %d dataset-mention deposit papers", program.id, counts_deposit
        )

    to_read, not_sampled = fulltext_selection(
        program, records, nih_funded, cfde_papers, set(passages)
    )
    counts = dict.fromkeys(("lake", "fetched", "cached", "no_fulltext", "not_sampled"), 0)
    counts["not_sampled"] = len(not_sampled)
    sem = asyncio.Semaphore(CONCURRENCY)
    user_rows: list[dict[str, object]] = []

    async def one(pid: str) -> None:
        r = records[pid]
        mentions = None
        source = None
        # no_fulltext also covers papers a program's policy does not read (GTEx: not
        # NIH-funded); not_sampled marks the NIH-funded papers left out of the sample.
        missing = "not_sampled" if pid in not_sampled else "no_fulltext"
        if pid in to_read and r["pmcid"] in passages:
            counts["lake"] += 1
            mentions, source = mentions_in_sections(passages[r["pmcid"]], program), "pmc_lake"
        elif pid in to_read:
            xml, cached = await fetch_xml(r["pmcid"], client, sem)
            if xml is None:
                counts["no_fulltext"] += 1
            else:
                counts["cached" if cached else "fetched"] += 1
                try:
                    mentions, source = find_mentions(xml, program), "epmc"
                except Exception as exc:  # malformed JATS
                    logger.warning("%s %s: extraction failed: %s", program.id, pid, exc)
        team_hits = sorted(cores_by_paper.get(pid, set()) & team_cores)
        label = label_v1(
            mentions,
            team_grants=team_hits,
            dataset_mentions_deposit=r.get("pmcid") in deposit_pmcids,
            missing=missing,
        )
        user_rows.append(user_row(program.id, r, pid, source, label, team_hits))

    await asyncio.gather(*(one(pid) for pid in records))
    await upsert_users(user_rows)

    # Award dollars for every core project the NIH-funded papers acknowledge.
    cores = sorted({c for pid in nih_funded for c in cores_by_paper.get(pid, set())})
    counts["fy_records"] = await fy_projects(cores)
    labels: dict[str, int] = {}
    for row in user_rows:
        labels[str(row["label"])] = labels.get(str(row["label"]), 0) + 1
    counts |= {
        "papers": len(records),
        "nih_funded": len(nih_funded),
        "team_grants": len(team),
        "cores": len(cores),
        **{f"label_{k}": v for k, v in sorted(labels.items())},
    }
    logger.info("%s done: %s", program.id, counts)
    return counts


@flow("program-users")
async def program_users(
    programs: list[str] | None = None,
    *,
    limit: int | None = None,
    passages_path: Path | None = None,
    no_sample: bool = False,
) -> dict[str, dict[str, int]]:
    """Run the selected programs (default: all, in programs.yaml order).

    `passages_path`: JSONL from scripts/export_pmc_passages.py; those papers are read from
    the PMC lake export. `no_sample`: ignore ``fulltext_sample`` and read every eligible
    paper (with the lake, all NIH-funded GTEx papers).
    """
    selected = [p for p in load_programs() if not programs or p.id in programs]
    if no_sample:
        selected = [p.model_copy(update={"fulltext_sample": None}) for p in selected]
    passages = load_passages(passages_path) if passages_path else None
    cfde_cores = {
        r[0]
        for r in await fetch_all("SELECT DISTINCT core_project_number FROM raw.reporter_projects")
    }
    cfde_pmids = {
        str(r[0]) for r in await fetch_all("SELECT DISTINCT pmid FROM raw.reporter_publications")
    }
    out: dict[str, dict[str, int]] = {}
    async with httpx.AsyncClient(timeout=120.0) as client:
        for program in selected:
            out[program.id] = await run_program(
                program,
                client,
                cfde_cores=cfde_cores,
                cfde_pmids=cfde_pmids,
                limit=limit,
                passages=passages,
            )
    return out


if __name__ == "__main__":
    import argparse

    ids = [p.id for p in load_programs()]
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    p.add_argument("--program", action="append", choices=ids, default=None)
    p.add_argument("--limit", type=int, default=None, help="papers per program (partial runs)")
    p.add_argument("--passages", type=Path, default=None, help="PMC lake passages JSONL")
    p.add_argument("--no-sample", action="store_true", help="ignore fulltext_sample")
    a = p.parse_args()
    print(
        asyncio.run(
            program_users(a.program, limit=a.limit, passages_path=a.passages, no_sample=a.no_sample)
        )
    )
