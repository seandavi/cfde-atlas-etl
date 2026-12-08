"""Postgres sink for raw.epmc_papers / raw.dataset_mention_hits / raw.dataset_mentions (0038)."""

from __future__ import annotations

import json
from typing import Any

from cfde_atlas_etl.mentions.extract import METHOD, Mention
from cfde_atlas_etl.sinks.postgres import _executemany

UPSERT_PAPER_SQL = """
INSERT INTO raw.epmc_papers (epmc_id, source, pmid, pmcid, doi, pub_year, title, record, fetched_at)
VALUES (%(epmc_id)s, %(source)s, %(pmid)s, %(pmcid)s, %(doi)s, %(pub_year)s, %(title)s,
        %(record)s, NOW())
ON CONFLICT (source, epmc_id) DO UPDATE SET
    pmid = EXCLUDED.pmid, pmcid = EXCLUDED.pmcid, doi = EXCLUDED.doi,
    pub_year = EXCLUDED.pub_year, title = EXCLUDED.title, record = EXCLUDED.record,
    fetched_at = NOW();
"""

UPSERT_HIT_SQL = """
INSERT INTO raw.dataset_mention_hits (pattern_id, epmc_query, source, epmc_id, fetched_at)
VALUES (%(pattern_id)s, %(epmc_query)s, %(source)s, %(epmc_id)s, NOW())
ON CONFLICT (pattern_id, epmc_query, source, epmc_id) DO UPDATE SET fetched_at = NOW();
"""

UPSERT_MENTION_SQL = """
INSERT INTO raw.dataset_mentions
    (pmcid, pmid, identifier, pattern_id, resource, raw_match, sections, n_occurrences,
     sentence, context, relation, method, fetched_at)
VALUES
    (%(pmcid)s, %(pmid)s, %(identifier)s, %(pattern_id)s, %(resource)s, %(raw_match)s,
     %(sections)s, %(n_occurrences)s, %(sentence)s, %(context)s, %(relation)s, %(method)s, NOW())
ON CONFLICT (pmcid, identifier) DO UPDATE SET
    pmid = EXCLUDED.pmid, pattern_id = EXCLUDED.pattern_id, resource = EXCLUDED.resource,
    raw_match = EXCLUDED.raw_match, sections = EXCLUDED.sections,
    n_occurrences = EXCLUDED.n_occurrences, sentence = EXCLUDED.sentence,
    context = EXCLUDED.context,
    relation = CASE WHEN raw.dataset_mentions.method = EXCLUDED.method
                    THEN EXCLUDED.relation ELSE raw.dataset_mentions.relation END,
    method = CASE WHEN raw.dataset_mentions.method = EXCLUDED.method
                  THEN EXCLUDED.method ELSE raw.dataset_mentions.method END,
    fetched_at = NOW();
"""


def paper_row(r: dict[str, Any]) -> dict[str, object]:
    year = r.get("pubYear")
    return {
        "epmc_id": str(r["id"]),
        "source": r["source"],
        "pmid": r.get("pmid"),
        "pmcid": r.get("pmcid"),
        "doi": (r.get("doi") or "").lower() or None,
        "pub_year": int(year) if year else None,
        "title": r.get("title"),
        "record": json.dumps(r),
    }


async def upsert_papers(records: list[dict[str, Any]]) -> int:
    return await _executemany(UPSERT_PAPER_SQL, [paper_row(r) for r in records])


async def upsert_hits(hits: list[tuple[str, str, str, str]]) -> int:
    """hits: (pattern_id, epmc_query, source, epmc_id)."""
    keys = ("pattern_id", "epmc_query", "source", "epmc_id")
    return await _executemany(UPSERT_HIT_SQL, [dict(zip(keys, h, strict=True)) for h in hits])


async def upsert_mentions(rows: list[tuple[str, str | None, Mention]]) -> int:
    """rows: (pmcid, pmid, mention). A label from a different method (e.g. a classifier) wins."""
    payloads: list[dict[str, object]] = [
        {
            "pmcid": pmcid,
            "pmid": pmid,
            "identifier": m.identifier,
            "pattern_id": m.pattern_id,
            "resource": m.resource,
            "raw_match": m.raw_match,
            "sections": m.sections,
            "n_occurrences": m.n_occurrences,
            "sentence": m.sentence,
            "context": m.context,
            "relation": m.relation,
            "method": METHOD,
        }
        for pmcid, pmid, m in rows
    ]
    return await _executemany(UPSERT_MENTION_SQL, payloads)
