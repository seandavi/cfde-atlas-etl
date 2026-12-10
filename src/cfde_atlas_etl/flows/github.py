"""Flow: GitHub activity per CFDE core project.

Discovery: search GitHub repositories by core_project_number. Each match
becomes one row in raw.github_repo_core_projects (many-to-many; one repo
can match multiple core projects).

Per-repo: pull repo meta, stars (with per-star timestamps), forks, commits,
issues+PRs, contributors, languages, releases.

Graph staging (#131): the same search over every grant the graph cares about (the CFDE
awards above, the program and center grants of cfde_programs.yaml, and the
cfde_data_producer grants of the latest graph build), plus the GitHub repos the DRC
code-asset registry (analytics.drc_code) lists, is staged as source `github`:
repos.ndjson.gz (repo objects as the API returns them), grant_hits.ndjson.gz (grant, repo,
whether a topic equals the grant number) and drc_code.ndjson.gz (the DRC rows used). The
raw.github_* tables (atlas analytics) keep only the CFDE awards' repos.

    uv run python -m cfde_atlas_etl.flows.github                       # whole flow
    uv run python -m cfde_atlas_etl.flows.github --stage-only U24OD036472 ...  # staging only

Requires GITHUB_TOKEN in env. Without one, the unauthenticated rate limit
(60/hr) makes this flow useless.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
import os
import re
from typing import Any

import duckdb
import httpx
import psycopg

from cfde_atlas_etl import staging
from cfde_atlas_etl.cfde_programs import load_registry
from cfde_atlas_etl.config import get_settings
from cfde_atlas_etl.runlog import flow, retry
from cfde_atlas_etl.sinks.github import (
    update_features,
    upsert_citation,
    upsert_commits,
    upsert_contributors,
    upsert_forks,
    upsert_issues,
    upsert_languages,
    upsert_readme,
    upsert_releases,
    upsert_repo_core_links,
    upsert_repos,
    upsert_stars,
)
from cfde_atlas_etl.sources.github import (
    file_exists,
    get_citation_cff,
    get_commits,
    get_community_profile,
    get_contributors,
    get_forks,
    get_issues,
    get_languages,
    get_readme,
    get_releases,
    get_repo,
    get_stargazers,
    get_workflow_files_count,
    search_repos,
)

logger = logging.getLogger(__name__)

REPO_CONCURRENCY = int(os.environ.get("CFDE_GITHUB_REPO_CONCURRENCY", "4"))
# GitHub search API has its own rate limit independent of core REST:
# 30 req/min authenticated, 10 req/min unauth. Serialize search calls
# with a wall-clock gap to stay under the cap.
SEARCH_MIN_INTERVAL = 2.1  # seconds between consecutive search calls -> ~28 req/min
# Search allows 5 boolean operators: 6 grants per query, a hit is credited to the grants in
# its topics, name or description (grant_hit).
SEARCH_BATCH = 6


async def load_core_project_numbers() -> list[str]:
    settings = get_settings()
    async with (
        await psycopg.AsyncConnection.connect(settings.database_url) as conn,
        conn.cursor() as cur,
    ):
        await cur.execute(
            "SELECT DISTINCT core_project_number "
            "FROM raw.reporter_projects "
            "WHERE core_project_number IS NOT NULL"
        )
        rows = await cur.fetchall()
    return [r[0] for r in rows]


def registry_grants() -> list[str]:
    reg = load_registry()
    return [g.core for p in reg.programs for g in p.grants] + [c.grant for c in reg.centers]


def producer_grants() -> list[str]:
    """cfde_data_producer grants of the latest graph build ([] before the first build)."""
    from cfde_atlas_etl.graph_build import out_root  # ponytail: lazy, graph_build is heavy

    path = out_root() / "latest" / "nodes" / "grant.parquet"
    if not path.exists():
        logger.warning("no graph build at %s: cfde_data_producer grants not searched", path)
        return []
    q = f"SELECT core_project_number FROM '{path}' WHERE cfde_data_producer"
    return [r[0] for r in duckdb.sql(q).fetchall()]


GITHUB_REPO = re.compile(r"^https?://(?:www\.)?github\.com/([\w.-]+)/([\w.-]+)", re.I)


def github_repo(url: str) -> str | None:
    """owner/repo of a github.com URL (any deeper path dropped), lower-cased; else None."""
    m = GITHUB_REPO.match(url.strip())
    if not m:
        return None
    return f"{m[1]}/{m[2].removesuffix('.git')}".lower()


async def load_drc_code() -> list[dict[str, Any]]:
    """DRC code assets that are GitHub URLs, with their DCC (one row per asset and DCC)."""
    settings = get_settings()
    async with (
        await psycopg.AsyncConnection.connect(settings.database_url) as conn,
        conn.cursor() as cur,
    ):
        await cur.execute(
            "SELECT c.code_url, c.asset_type, c.name, a.dcc_id, coalesce(a.deleted, false),"
            " a.dcc_approved, a.drc_approved, c.data_refreshed_at "
            "FROM analytics.drc_code c "
            "LEFT JOIN analytics.drc_dcc_assets a ON a.asset_url = c.code_url "
            "WHERE c.code_url ILIKE '%github.com/%'"
        )
        rows = await cur.fetchall()
    keys = [
        "asset_url",
        "asset_type",
        "name",
        "dcc_id",
        "deleted",
        "dcc_approved",
        "drc_approved",
        "data_refreshed_at",
    ]
    out = [dict(zip(keys, r, strict=True)) for r in rows]
    for r in out:
        r["repo"] = github_repo(r["asset_url"])
    return out


def grant_hit(grant: str, repo: dict[str, Any]) -> bool:
    """The grant number is one of the repo's topics or in its name or description."""
    g = grant.lower()
    text = f"{repo.get('name') or ''} {repo.get('description') or ''}".lower()
    return g in (repo.get("topics") or []) or g in text


async def all_grants() -> tuple[list[str], list[str]]:
    """(every grant to search, the CFDE core projects among them)."""
    core_projects = await load_core_project_numbers()
    return sorted({*core_projects, *registry_grants(), *producer_grants()}), core_projects


async def stage_github(
    grants: list[str], drc: list[dict[str, Any]], client: httpx.AsyncClient
) -> dict[str, list[dict[str, Any]]]:
    """Search every grant, fetch the DRC repos, stage source `github`; return hits per grant."""
    hits: dict[str, list[dict[str, Any]]] = {}
    failed: list[str] = []
    batches = [grants[i : i + SEARCH_BATCH] for i in range(0, len(grants), SEARCH_BATCH)]
    for i, batch in enumerate(batches):
        if i > 0:
            await asyncio.sleep(SEARCH_MIN_INTERVAL)
        try:
            found = (await discover_repos(" OR ".join(batch), client))[1]
        except Exception as exc:
            logger.warning("discover_repos failed for %s: %s", batch, exc)
            failed += batch
            continue
        for g in batch:
            hits[g] = [r for r in found if grant_hit(g, r)]
    if grants and not hits:  # keep the previous staged run rather than an empty one
        raise RuntimeError(f"GitHub search failed for all {len(grants)} grants")
    repos = {int(r["id"]): r for rs in hits.values() for r in rs}
    by_name = {r["full_name"].lower(): r for r in repos.values()}
    drc_missing: list[str] = []
    for name in sorted({r["repo"] for r in drc if r["repo"]} - set(by_name)):
        try:
            r = await get_repo(*name.split("/"), client=client)
        except httpx.HTTPStatusError as exc:  # gone or private: the DRC row stays, no node
            logger.warning("DRC repo %s: %s", name, exc.response.status_code)
            drc_missing.append(name)
            continue
        repos[int(r["id"])] = r
        by_name[name] = r
    for r in drc:  # the canonical name, in case the repo was renamed or moved
        hit = by_name.get(r["repo"] or "")
        r["full_name"] = hit["full_name"] if hit else None
    grant_hits = [
        {
            "grant": g,
            "repo_id": r["id"],
            "full_name": r["full_name"],
            "topic_match": g.lower() in (r.get("topics") or []),
        }
        for g, rs in sorted(hits.items())
        for r in rs
    ]
    meta = {
        "grants_searched": len(grants),
        "grants_failed": failed,
        "drc_missing": drc_missing,
        "query": f"GET /search/repositories?q=<{SEARCH_BATCH} core project numbers joined by OR>"
        " (matches name, description, topics)",
    }
    with staging.stage("github", meta=meta) as run:
        # the build reads as_of here, not from manifest.json: an optional source's empty run
        # ({{staged?:github}}) only has empty ndjson.gz files
        run.write_ndjson("run", [{"as_of": dt.datetime.now(dt.UTC).isoformat()}])
        run.write_ndjson("repos", sorted(repos.values(), key=lambda r: r["full_name"].lower()))
        run.write_ndjson("grant_hits", grant_hits)
        run.write_ndjson("drc_code", drc)
    logger.info(
        "staged %d repos, %d grant hits, %d DRC rows", len(repos), len(grant_hits), len(drc)
    )
    return hits


@retry(3, 30)
async def discover_repos(
    query: str,
    client: httpx.AsyncClient,
) -> tuple[str, list[dict[str, Any]]]:
    hits = await search_repos(query, client=client)
    return query, hits


@retry(3, 30)
async def load_repo_details(
    repo: dict[str, Any],
    discovered_under: list[str],
    client: httpx.AsyncClient,
) -> int:
    owner = (repo.get("owner") or {}).get("login")
    name = repo.get("name")
    if not owner or not name:
        return 0

    full = await get_repo(owner, name, client=client)
    repo_id = int(full["id"])

    # Split the gather into two batches so pyrefly can unify return types per batch:
    # batch_lists is uniformly list[dict[str, Any]]; languages is dict[str, int].
    stars, forks, commits, issues, contributors, releases = await asyncio.gather(
        get_stargazers(owner, name, client=client),
        get_forks(owner, name, client=client),
        get_commits(owner, name, client=client),
        get_issues(owner, name, client=client),
        get_contributors(owner, name, client=client),
        get_releases(owner, name, client=client),
    )
    languages = await get_languages(owner, name, client=client)

    await upsert_repos([full])
    await upsert_repo_core_links(repo_id, discovered_under)
    await upsert_stars(repo_id, stars)
    await upsert_forks(repo_id, forks)
    await upsert_commits(repo_id, commits)
    await upsert_issues(repo_id, issues)
    await upsert_contributors(repo_id, contributors)
    await upsert_languages(repo_id, languages)
    await upsert_releases(repo_id, releases)

    # Enrichment: README + CITATION.cff + sustainability flags.
    # Each is best-effort; per-call failure leaves the corresponding flag NULL/false.
    profile = await get_community_profile(owner, name, client=client)
    files = (profile.get("files") or {}) if isinstance(profile, dict) else {}

    readme_payload = await get_readme(owner, name, client=client)
    if readme_payload is not None:
        await upsert_readme(repo_id, readme_payload)

    cff = await get_citation_cff(owner, name, client=client)
    if cff is not None:
        await upsert_citation(repo_id, cff)

    workflow_files = await get_workflow_files_count(owner, name, client=client)

    # community/profile does not surface SECURITY / FUNDING — check directly.
    has_security = await file_exists(owner, name, "SECURITY.md", client=client)
    has_funding = await file_exists(owner, name, ".github/FUNDING.yml", client=client)

    features = {
        "has_readme": bool(files.get("readme")) or readme_payload is not None,
        "has_security": has_security,
        "has_contributing": bool(files.get("contributing")),
        "has_coc": bool(files.get("code_of_conduct")),
        "has_citation": cff is not None,
        "has_funding": has_funding,
        "workflow_files": workflow_files,
    }
    await update_features(repo_id, features)

    return repo_id


@flow("load-github")
async def load_github() -> int:
    if not os.environ.get("GITHUB_TOKEN"):
        logger.warning(
            "GITHUB_TOKEN not set — skipping the GitHub flow entirely. "
            "Unauthenticated GH search is capped at 60 req/hr; running this flow "
            "without a token just burns retry budget without producing rows."
        )
        return 0

    grants, core_projects = await all_grants()
    logger.info(
        "Discovering GitHub repos for %d grants (%d CFDE core projects)",
        len(grants),
        len(core_projects),
    )

    async with httpx.AsyncClient(timeout=60.0, follow_redirects=True) as client:
        # Discovery is serialized inside stage_github: GH search caps at 30 req/min auth
        # and concurrent bursts trip 403 even with a token.
        hits = await stage_github(grants, await load_drc_code(), client)
        # raw.github_* (atlas analytics): the CFDE awards' repos only, as before
        discovery_results = [(cp, hits[cp]) for cp in core_projects if cp in hits]

        # Group: repo_id -> (repo_dict, [core_project_numbers, ...])
        groups: dict[int, tuple[dict[str, Any], list[str]]] = {}
        for cp, found in discovery_results:
            for repo in found:
                rid = int(repo["id"])
                if rid not in groups:
                    groups[rid] = (repo, [])
                groups[rid][1].append(cp)

        logger.info(
            "Resolved %d unique repos across %d core projects", len(groups), len(core_projects)
        )

        sem = asyncio.Semaphore(REPO_CONCURRENCY)

        async def one(repo: dict[str, Any], cps: list[str]) -> int:
            async with sem:
                try:
                    return await load_repo_details(repo, cps, client)
                except Exception as exc:
                    logger.warning(
                        "load_repo_details failed for %s: %s",
                        repo.get("full_name"),
                        exc,
                    )
                    return 0

        outcomes = await asyncio.gather(*(one(r, sorted(set(cps))) for r, cps in groups.values()))
        ok = sum(1 for x in outcomes if x)

    logger.info("GitHub flow complete: %d of %d repos landed", ok, len(groups))
    return ok


async def _stage_only(grants: list[str]) -> None:
    grants = grants or (await all_grants())[0]
    async with httpx.AsyncClient(timeout=60.0, follow_redirects=True) as client:
        await stage_github(grants, await load_drc_code(), client)


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--stage-only",
        nargs="*",
        metavar="GRANT",
        help="stage source github for these grants (default: all); no raw.* writes",
    )
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if a.stage_only is None:
        asyncio.run(load_github())
    else:
        asyncio.run(_stage_only(a.stage_only))
