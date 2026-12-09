"""Postgres sink for flows.program_users (migration 0041)."""

from __future__ import annotations

import json
from typing import Any, LiteralString

import psycopg

from cfde_atlas_etl.config import get_settings
from cfde_atlas_etl.program_users.label import METHOD, Label
from cfde_atlas_etl.sinks.postgres import _executemany

UPSERT_PROGRAM_SQL = """
INSERT INTO raw.program_user_programs (program, name, resource, queries, fulltext, fetched_at)
VALUES (%(program)s, %(name)s, %(resource)s, %(queries)s, %(fulltext)s, NOW())
ON CONFLICT (program) DO UPDATE SET
    name = EXCLUDED.name, resource = EXCLUDED.resource, queries = EXCLUDED.queries,
    fulltext = EXCLUDED.fulltext, fetched_at = NOW();
"""

INSERT_HIT_SQL = """
INSERT INTO raw.program_user_hits (program, epmc_query, source, epmc_id, fetched_at)
VALUES (%(program)s, %(epmc_query)s, %(source)s, %(epmc_id)s, NOW())
ON CONFLICT (program, epmc_query, source, epmc_id) DO UPDATE SET fetched_at = NOW();
"""

INSERT_TEAM_GRANT_SQL = """
INSERT INTO raw.program_team_grants (program, core_project_number, project_title, via, fetched_at)
VALUES (%(program)s, %(core_project_number)s, %(project_title)s, %(via)s, NOW())
ON CONFLICT (program, core_project_number) DO UPDATE SET
    project_title = EXCLUDED.project_title, via = EXCLUDED.via, fetched_at = NOW();
"""

UPSERT_PAPER_GRANT_SQL = """
INSERT INTO raw.paper_nih_grants
    (paper_id, grant_key, via, pmid, core_project_number, activity_code, ic_code, ic,
     mechanism_class, grant_id, agency, fetched_at)
VALUES
    (%(paper_id)s, %(grant_key)s, %(via)s, %(pmid)s, %(core_project_number)s,
     %(activity_code)s, %(ic_code)s, %(ic)s, %(mechanism_class)s, %(grant_id)s, %(agency)s,
     NOW())
ON CONFLICT (paper_id, grant_key, via) DO UPDATE SET
    pmid = EXCLUDED.pmid, core_project_number = EXCLUDED.core_project_number,
    activity_code = EXCLUDED.activity_code, ic_code = EXCLUDED.ic_code, ic = EXCLUDED.ic,
    mechanism_class = EXCLUDED.mechanism_class, grant_id = EXCLUDED.grant_id,
    agency = EXCLUDED.agency, fetched_at = NOW();
"""

UPSERT_FY_PROJECT_SQL = """
INSERT INTO raw.reporter_grant_fy_projects (project_num, core_project_number, fiscal_year, source,
                                            fetched_at)
VALUES (%(project_num)s, %(core_project_number)s, %(fiscal_year)s, %(source)s, NOW())
ON CONFLICT (project_num) DO UPDATE SET
    core_project_number = EXCLUDED.core_project_number, fiscal_year = EXCLUDED.fiscal_year,
    source = EXCLUDED.source, fetched_at = NOW();
"""

# A label written by another method (a classifier) survives a heuristic re-run; the
# evidence columns always refresh.
UPSERT_USER_SQL = """
INSERT INTO raw.program_users
    (program, paper_id, source, epmc_id, pmid, pmcid, has_fulltext, fulltext_source, label,
     method, confidence, cues, sections, n_mentions, sentence, context, team_grants, fetched_at)
VALUES
    (%(program)s, %(paper_id)s, %(source)s, %(epmc_id)s, %(pmid)s, %(pmcid)s, %(has_fulltext)s,
     %(fulltext_source)s, %(label)s, %(method)s, NULL, %(cues)s, %(sections)s, %(n_mentions)s, %(sentence)s,
     %(context)s, %(team_grants)s, NOW())
ON CONFLICT (program, paper_id) DO UPDATE SET
    source = EXCLUDED.source, epmc_id = EXCLUDED.epmc_id, pmid = EXCLUDED.pmid,
    pmcid = EXCLUDED.pmcid, has_fulltext = EXCLUDED.has_fulltext,
    fulltext_source = EXCLUDED.fulltext_source,
    label = CASE WHEN raw.program_users.method = EXCLUDED.method
                 THEN EXCLUDED.label ELSE raw.program_users.label END,
    confidence = CASE WHEN raw.program_users.method = EXCLUDED.method
                      THEN NULL ELSE raw.program_users.confidence END,
    method = raw.program_users.method,
    cues = EXCLUDED.cues, sections = EXCLUDED.sections, n_mentions = EXCLUDED.n_mentions,
    sentence = EXCLUDED.sentence, context = EXCLUDED.context,
    team_grants = EXCLUDED.team_grants, fetched_at = NOW();
"""


async def fetch_all(
    sql: LiteralString, params: dict[str, object] | None = None
) -> list[tuple[Any, ...]]:
    async with (
        await psycopg.AsyncConnection.connect(get_settings().database_url) as conn,
        conn.cursor() as cur,
    ):
        await cur.execute(sql, params)
        return await cur.fetchall()


async def upsert_program(row: dict[str, object]) -> int:
    return await _executemany(UPSERT_PROGRAM_SQL, [row])


async def replace_hits(program: str, hits: list[tuple[str, str, str]]) -> int:
    """hits: (epmc_query, source, epmc_id). Replaces the program's hits in one transaction."""
    keys = ("epmc_query", "source", "epmc_id")
    payloads = [{"program": program, **dict(zip(keys, h, strict=True))} for h in hits]
    async with (
        await psycopg.AsyncConnection.connect(get_settings().database_url) as conn,
        conn.cursor() as cur,
    ):
        await cur.execute("DELETE FROM raw.program_user_hits WHERE program = %s", (program,))
        if payloads:
            await cur.executemany(INSERT_HIT_SQL, payloads)
        await conn.commit()
    return len(payloads)


async def replace_team_grants(program: str, rows: list[dict[str, object]]) -> int:
    payloads = [{"program": program, **r} for r in rows]
    async with (
        await psycopg.AsyncConnection.connect(get_settings().database_url) as conn,
        conn.cursor() as cur,
    ):
        await cur.execute("DELETE FROM raw.program_team_grants WHERE program = %s", (program,))
        if payloads:
            await cur.executemany(INSERT_TEAM_GRANT_SQL, payloads)
        await conn.commit()
    return len(payloads)


async def upsert_paper_grants(rows: list[dict[str, object]]) -> int:
    return await _executemany(UPSERT_PAPER_GRANT_SQL, rows)


async def upsert_fy_projects(records: list[dict[str, Any]]) -> int:
    payloads: list[dict[str, object]] = [
        {
            "project_num": r["project_num"],
            "core_project_number": r["core_project_num"],
            "fiscal_year": r["fiscal_year"],
            "source": json.dumps(r),
        }
        for r in records
    ]
    return await _executemany(UPSERT_FY_PROJECT_SQL, payloads)


def user_row(
    program: str,
    record: dict[str, Any],
    paper_id: str,
    fulltext_source: str | None,
    label: Label,
    team_grants: list[str],
) -> dict[str, object]:
    return {
        "program": program,
        "paper_id": paper_id,
        "source": record["source"],
        "epmc_id": str(record["id"]),
        "pmid": record.get("pmid"),
        "pmcid": record.get("pmcid"),
        "has_fulltext": fulltext_source is not None,
        "fulltext_source": fulltext_source,
        "label": label.label,
        "method": METHOD,
        "cues": label.cues,
        "sections": label.sections,
        "n_mentions": label.n_mentions,
        "sentence": label.sentence,
        "context": label.context,
        "team_grants": team_grants,
    }


async def upsert_users(rows: list[dict[str, object]]) -> int:
    return await _executemany(UPSERT_USER_SQL, rows)
