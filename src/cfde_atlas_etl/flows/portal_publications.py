"""Flow: portal-curated publication lists -> staged files (#116).

Programs curate "papers using our data". Each list is staged on its own
(`staging.stage(<program>_publications)`) as two files:

    records.ndjson.gz   the list as fetched, whole
    uses.ndjson.gz      one row per (paper, resource): the graph build's `uses` edges

Sources (docs/graph-research/portal-apis.md):

- impc: IMPC publications API, `status = reviewed` papers only (false positives and
  pending dropped); `consortiumPaper` -> consortium. -> resource:komp2 (KOMP2 is the
  Common Fund partner; its portal is IMPC's). komp_allele: the paper used a KOMP-made
  allele (symbol contains "(KOMP)"), the strict KOMP2 subset. The API has no production
  or phenotyping center fields, so there is no center test.
- lincs: LINCS publications API; `centerPub` -> consortium. -> resource:lincs
- cfde_workbench: records embedded in cfde.cloud/info/publications, one row per DCC tag
  (records without a DCC tag, e.g. R03-only, are kept in records but give no row).
- hubmap: HuBMAP Publication entities (publication DOI). -> resource:hubmap
- kidsfirst: Kids First portal publication posts (title + abstract only), matched to
  Europe PMC by exact normalized title (method epmc_title_exact-v1, a prediction).

Papers without a PMID are resolved through Europe PMC (DOI search) to a PMID, or to the
Europe PMC id (`epmc:<source>:<id>`, e.g. preprints) the graph already uses; papers it
can't resolve are counted in the manifest meta and get no row.

    uv run python -m cfde_atlas_etl.flows.portal_publications            # all programs
    uv run python -m cfde_atlas_etl.flows.portal_publications lincs hubmap
"""

from __future__ import annotations

import asyncio
import datetime as dt
import gzip
import html
import json
import logging
import re
from collections.abc import Awaitable, Callable
from typing import Any

import httpx

from cfde_atlas_etl.runlog import flow, retry
from cfde_atlas_etl.sources import epmc
from cfde_atlas_etl.staging import latest, stage

logger = logging.getLogger(__name__)

UA = {"User-Agent": "cfde-atlas-etl (github.com/seandavi/cfde-atlas-etl)"}
IMPC_URL = "https://www.ebi.ac.uk/mi/impc/publications/api/publications"
LINCS_URL = "https://lincsproject.org/LINCS/api/v1/publications"
WORKBENCH_URL = "https://cfde.cloud/info/publications"
HUBMAP_URL = "https://search.api.hubmapconsortium.org/v3/search"
KF_URL = "https://kidsfirstdrc.org/wp-json/wp/v2/publication"
TITLE_METHOD = "epmc_title_exact-v1"
EPMC_CONCURRENCY = 3

# Workbench DCC short_label -> resource slug (the C2M2 registry slugs where one exists).
WORKBENCH_SLUGS = {"Kids First": "kidsfirst", "Metabolomics": "metabolomics"}
LINCS_FLAGS = (
    "assayDevelopment",
    "dataAnalysis",
    "dataGeneration",
    "dataIntegration",
    "dataStandards",
    "signatureGeneration",
    "softwareDevelopment",
    "review",
    "analyticalMethodDevelopment",
)


# --------------------------------------------------------------------------- parsing


def clean_pmid(v: Any) -> str | None:
    """'42693487.0' / 42693487 / '' -> '42693487' / None."""
    s = str(v or "").strip().removesuffix(".0")
    return s if s.isdigit() else None


def norm_title(s: str) -> str:
    """Casefolded letters and digits only, after unescaping HTML and dropping tags."""
    s = re.sub(r"<[^>]+>", " ", html.unescape(s or ""))
    return re.sub(r"[\W_]+", "", s.casefold())


def workbench_records(page: str) -> list[dict[str, Any]]:
    """The publication records embedded in the Workbench page's Next.js flight data."""
    chunks = re.findall(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)', page)
    flight = "".join(json.loads(c) for c in chunks)
    i = flight.find('"publications":[')
    if i < 0:
        raise ValueError("no publications array in the Workbench page")
    records, _ = json.JSONDecoder().raw_decode(flight, i + len('"publications":'))
    return records


def paper_id(hit: dict[str, Any]) -> str:
    """Europe PMC hit -> graph paper node_id (pmid:..., else epmc:<source>:<id>)."""
    return f"pmid:{hit['pmid']}" if hit.get("pmid") else f"epmc:{hit['source']}:{hit['id']}"


def pick_title_match(title: str, hits: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The hit whose normalized title equals `title`'s; prefer one with a PMID, then the
    newest. None when no hit matches exactly."""
    want = norm_title(title)
    same = [h for h in hits if want and norm_title(h.get("title") or "") == want]
    same.sort(key=lambda h: (h.get("pmid") is None, -int(h.get("pubYear") or 0)))
    return same[0] if same else None


# --------------------------------------------------------------------------- fetching


@retry(5, 10)
async def _get(client: httpx.AsyncClient, url: str, **params: Any) -> httpx.Response:
    r = await client.get(url, params=params or None, headers=UA)
    r.raise_for_status()
    return r


@retry(5, 10)  # Europe PMC returns bursts of 500/503
async def _epmc(client: httpx.AsyncClient, query: str) -> list[dict[str, Any]]:
    r = await epmc._get(
        client,
        f"{epmc.BASE_URL}/search",
        {"query": query, "format": "json", "resultType": "lite", "pageSize": 25},
    )
    r.raise_for_status()
    return (r.json().get("resultList") or {}).get("result") or []


async def resolve(
    client: httpx.AsyncClient, dois: set[str], titles: set[str]
) -> tuple[dict[str, dict[str, Any]], dict[str, tuple[dict[str, Any] | None, int]]]:
    """Europe PMC lookups: DOI -> first hit (PMID preferred); title -> (exact match, hits)."""
    sem = asyncio.Semaphore(EPMC_CONCURRENCY)
    by_doi: dict[str, dict[str, Any]] = {}
    by_title: dict[str, tuple[dict[str, Any] | None, int]] = {}

    async def doi(d: str) -> None:
        async with sem:
            hits = await _epmc(client, f'DOI:"{d}"')
        hits.sort(key=lambda h: h.get("pmid") is None)
        if hits:
            by_doi[d.lower()] = hits[0]

    async def title(t: str) -> None:
        q = re.sub(r'["\\]', " ", html.unescape(t)).strip()
        async with sem:
            hits = await _epmc(client, f'TITLE:"{q}"')
        by_title[t] = (pick_title_match(t, hits), len(hits))

    await asyncio.gather(*(doi(d) for d in dois), *(title(t) for t in titles))
    return by_doi, by_title


def _row(
    program: str, resource: str, pid: str, title: str | None, year: Any, **kw: Any
) -> dict[str, Any]:
    return {
        "source": f"{program}_publications",
        "paper_id": pid,
        "title": title,
        "pub_year": int(year) if str(year or "").isdigit() else None,
        "resource": resource,
        "consortium": kw.pop("consortium", None),
        "komp_allele": kw.pop("komp_allele", None),
        "allele_projects": kw.pop("allele_projects", None),
        "primary_knowledge_source": f"dcc_api:{program}",
        "knowledge_level": kw.pop("knowledge_level", "knowledge_assertion"),
        "agent_type": kw.pop("agent_type", "manual_agent"),
        "method": kw.pop("method", None),
        "evidence": kw.pop("evidence"),
    }


def _by_doi(
    pmid: str | None, doi: str | None, by_doi: dict[str, dict[str, Any]]
) -> tuple[str | None, dict[str, Any] | None]:
    """paper_id from a PMID, else from the DOI's Europe PMC hit; plus that hit."""
    if pmid:
        return f"pmid:{pmid}", None
    hit = by_doi.get((doi or "").lower())
    return (paper_id(hit), hit) if hit else (None, None)


async def impc(client: httpx.AsyncClient) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    page = 0
    while True:  # pages of 1,000 take 5-60 s and hit the proxy's timeout (502/503)
        d = (await _get(client, IMPC_URL, page=page, size=250)).json()
        out += d["_embedded"]["publications"]
        page += 1
        if page >= d["page"]["totalPages"]:
            return out


def impc_uses(records: list[dict[str, Any]], by_doi: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for p in records:
        if p.get("status") != "reviewed":
            continue
        pid, _ = _by_doi(clean_pmid(p.get("pmid")), p.get("doi"), by_doi)
        if not pid:
            continue
        alleles = p.get("alleles") or []
        ev = {
            "status": p["status"],
            "datasource": p.get("datasource"),
            "alleles": sorted({a["acc"] for a in alleles if a.get("acc")}),
            "projects": sorted({a["project"] for a in alleles if a.get("project")}),
            "komp_alleles": sorted(
                a["alleleSymbol"] for a in alleles if "(KOMP)" in (a.get("alleleSymbol") or "")
            ),
        }
        rows.append(
            _row("impc", "komp2", pid, p.get("title"), p.get("pubYear"),
                 consortium=p.get("consortiumPaper"), komp_allele=bool(ev["komp_alleles"]),
                 allele_projects=ev["projects"],
                 evidence=ev)
        )  # fmt: skip
    return rows


async def lincs(client: httpx.AsyncClient) -> list[dict[str, Any]]:
    return (await _get(client, LINCS_URL)).json()


def lincs_uses(records: list[dict[str, Any]], by_doi: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for p in records:
        pid, _ = _by_doi(clean_pmid(p.get("pmId")), p.get("doi"), by_doi)
        if not pid:
            continue
        ev = {"lincs_id": p["id"], "flags": sorted(f for f in LINCS_FLAGS if p.get(f))}
        rows.append(
            _row("lincs", "lincs", pid, p.get("articleName"), p.get("yearPublished"),
                 consortium=p.get("centerPub") == 1, evidence=ev)
        )  # fmt: skip
    return rows


async def cfde_workbench(client: httpx.AsyncClient) -> list[dict[str, Any]]:
    return workbench_records((await _get(client, WORKBENCH_URL)).text)


def cfde_workbench_uses(
    records: list[dict[str, Any]], by_doi: dict[str, Any]
) -> list[dict[str, Any]]:
    rows = []
    for p in records:
        pid, _ = _by_doi(clean_pmid(p.get("pmid")), p.get("doi"), by_doi)
        if not pid:
            continue
        for d in p.get("dccs") or []:
            label = d["dcc"]["short_label"]
            ev = {
                "workbench_id": p["id"],
                "dcc": label,
                "landmark": p.get("landmark"),
                "r03s": sorted(r["r03"]["grant_num"] for r in p.get("r03s") or []),
                "keywords": p.get("keywords"),
            }
            slug = WORKBENCH_SLUGS.get(label) or re.sub(r"\W+", "", label.lower())
            rows.append(
                _row("cfde_workbench", slug, pid, p.get("title"), p.get("year"), evidence=ev)
            )
    return rows


async def hubmap(client: httpx.AsyncClient) -> list[dict[str, Any]]:
    body = {"size": 1000, "query": {"term": {"entity_type.keyword": "Publication"}}}
    r = await client.post(HUBMAP_URL, json=body, headers=UA, timeout=120)
    r.raise_for_status()
    return [h["_source"] for h in r.json()["hits"]["hits"]]


def hubmap_uses(records: list[dict[str, Any]], by_doi: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for p in records:
        pid, hit = _by_doi(None, p.get("publication_doi"), by_doi)
        if not pid or not hit:
            continue
        coll = p.get("associated_collection") or {}
        ev = {
            "hubmap_id": p.get("hubmap_id"),
            "uuid": p.get("uuid"),
            "publication_doi": p.get("publication_doi"),
            "publication_status": p.get("publication_status"),
            "group_name": p.get("group_name"),
            "collection_doi": coll.get("registered_doi"),
            "n_ancestors": len(p.get("ancestor_ids") or []),
            "resolved_via": "epmc_doi",
        }
        rows.append(_row("hubmap", "hubmap", pid, p.get("title"), hit.get("pubYear"), evidence=ev))
    return rows


async def kidsfirst(client: httpx.AsyncClient) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    page = 1
    while True:
        r = await _get(client, KF_URL, per_page=100, page=page)
        out += r.json()
        if page >= int(r.headers.get("x-wp-totalpages", page)):
            return out
        page += 1


def kf_title(p: dict[str, Any]) -> str:
    return re.sub(r"<[^>]+>", "", html.unescape(p["title"]["rendered"])).strip()


def kidsfirst_uses(
    records: list[dict[str, Any]], by_title: dict[str, tuple[dict[str, Any] | None, int]]
) -> list[dict[str, Any]]:
    rows = []
    for p in records:
        t = kf_title(p)
        hit, n = by_title.get(t, (None, 0))
        if not hit:
            continue
        ev = {"kf_post_id": p["id"], "link": p.get("link"), "kf_title": t,
              "epmc_title": hit.get("title"), "epmc_hits": n}  # fmt: skip
        rows.append(
            _row("kidsfirst", "kidsfirst", paper_id(hit), hit.get("title"), hit.get("pubYear"),
                 knowledge_level="prediction", agent_type="automated_agent",
                 method=TITLE_METHOD, evidence=ev)
        )  # fmt: skip
    return rows


def previous_title_matches() -> dict[str, tuple[dict[str, Any] | None, int]]:
    """Kids First title -> (Europe PMC hit, hits) from the last run; unmatched titles are
    left out so they're searched again."""
    try:
        path = latest("kidsfirst_publications") / "title_matches.ndjson.gz"
    except FileNotFoundError:
        return {}
    if not path.exists():
        return {}
    with gzip.open(path, "rt") as f:
        rows = [json.loads(line) for line in f]
    return {r["title"]: (r["hit"], r["n_hits"]) for r in rows if r["hit"]}


def _dois(program: str, records: list[dict[str, Any]]) -> set[str]:
    """DOIs that need a Europe PMC lookup (no PMID on the record)."""
    pmid_key, doi_key = {
        "impc": ("pmid", "doi"),
        "lincs": ("pmId", "doi"),
        "cfde_workbench": ("pmid", "doi"),
        "hubmap": ("_", "publication_doi"),
    }[program]
    return {r[doi_key] for r in records if r.get(doi_key) and not clean_pmid(r.get(pmid_key))}


Fetch = Callable[[httpx.AsyncClient], Awaitable[list[dict[str, Any]]]]
Uses = Callable[[list[dict[str, Any]], dict[str, Any]], list[dict[str, Any]]]
PROGRAMS: dict[str, tuple[Fetch, Uses, str]] = {  # program -> (fetch, rows, endpoint)
    "impc": (impc, impc_uses, IMPC_URL),
    "lincs": (lincs, lincs_uses, LINCS_URL),
    "cfde_workbench": (cfde_workbench, cfde_workbench_uses, WORKBENCH_URL),
    "hubmap": (hubmap, hubmap_uses, HUBMAP_URL),
    "kidsfirst": (kidsfirst, kidsfirst_uses, KF_URL),
}


async def stage_program(client: httpx.AsyncClient, program: str) -> dict[str, int]:
    fetch, uses, url = PROGRAMS[program]
    fetched_at = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
    meta: dict[str, Any] = {"endpoint": url, "fetched_at": fetched_at}
    with stage(f"{program}_publications", meta=meta) as run:
        records = await fetch(client)
        if program == "kidsfirst":
            # title searches are slow (~5 s each): reuse the last run's matches
            cached = previous_title_matches()
            todo = {kf_title(p) for p in records} - cached.keys()
            _, by_title = await resolve(client, set(), todo)
            by_title |= cached
            rows = uses(records, by_title)
            run.write_ndjson(
                "title_matches",
                (
                    {"title": t, "hit": h, "n_hits": n}
                    for t, (h, n) in sorted(by_title.items(), key=lambda kv: kv[0])
                ),
            )
            meta["method"], meta["titles_searched"] = TITLE_METHOD, len(todo)
        else:
            dois = _dois(program, records)
            by_doi, _ = await resolve(client, dois, set())
            rows = uses(records, by_doi)
            meta["dois_looked_up"], meta["dois_resolved"] = len(dois), len(by_doi)
        for r in rows:
            r["fetched_at"] = fetched_at
        run.write_ndjson("records", records)
        run.write_ndjson("uses", rows)
        meta["records"], meta["uses_rows"] = len(records), len(rows)
        meta["papers"] = len({r["paper_id"] for r in rows})
    logger.info("staged %s_publications: %s", program, meta)
    return {"records": len(records), "uses": len(rows)}


@flow("portal-publications")
async def portal_publications(programs: list[str] | None = None) -> dict[str, int]:
    """Stage each program's list. A failing program (IMPC's API is often down) is logged
    and keeps its previous run; the flow fails only when every program does."""
    counts: dict[str, int] = {}
    failed: list[str] = []
    async with httpx.AsyncClient(timeout=300.0, follow_redirects=True) as client:
        for program in programs or list(PROGRAMS):
            try:
                c = await stage_program(client, program)
                counts.update({f"{program}_{k}": v for k, v in c.items()})
            except Exception:
                logger.exception("portal publications: %s failed, previous run kept", program)
                failed.append(program)
                counts[f"{program}_failed"] = 1
    if failed and len(failed) == len(programs or PROGRAMS):
        raise RuntimeError(f"portal publications failed for {failed}")
    return counts


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("programs", nargs="*", help=f"default all: {', '.join(PROGRAMS)}")
    a = p.parse_args()
    if bad := set(a.programs) - set(PROGRAMS):
        p.error(f"unknown programs {sorted(bad)}")
    print(asyncio.run(portal_publications(a.programs or None)))
