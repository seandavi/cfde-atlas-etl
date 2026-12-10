"""Metabolomics Workbench REST client and mwTab header parser (#98).

API: https://www.metabolomicsworkbench.org/tools/mw_rest.php

- `rest/study/study_id/ST/summary`: every public study in one call.
- `rest/study/study_id/<ST>/mwtab/txt`: the study's mwTab. Only the header (#PROJECT and
  #STUDY sections) is read; the stream is closed at the first `#SUBJECT` line, because
  the data blocks that follow run to megabytes.
"""

from __future__ import annotations

import re
from typing import Any

import httpx

from cfde_atlas_etl.runlog import retry

BASE_URL = "https://www.metabolomicsworkbench.org/rest"
HEADER_END = "#SUBJECT"

DOI = re.compile(r"10\.\d{4,9}/[^\s\"'<>,;]+")
PMID = re.compile(
    r"(?:PMID|PubMed|pubmed(?:\.ncbi\.nlm\.nih\.gov)?)\s*(?:ID)?[:/#\s]*(\d{5,9})\b", re.I
)
PMCID = re.compile(r"\bPMC\d{5,9}\b")
# NIH award as written: optional type digit, activity code with a digit in it (R01, U54,
# UL1, DP2, OT2, ...), IC, serial. graph.core_project() normalizes the match; bare
# "AG006786" (no activity code) is not taken.
GRANT = re.compile(r"\b(?:\d\s?)?[A-Z](?:\d[0-9A-Z]|[A-Z]\d)\s?-?\s?[A-Z]{2}\s?-?\s?\d{5,6}\b")


def parse_header(text: str) -> dict[str, Any]:
    """mwTab header -> {ids from the first line, 'PR:INSTITUTE': ..., ...}. Wrapped fields
    (the same key on consecutive lines) are joined with a space."""
    out: dict[str, Any] = {}
    for line in text.splitlines():
        if line.startswith("#METABOLOMICS WORKBENCH"):
            out.update(dict(re.findall(r"(\w+_ID):(\S+)", line)))
            continue
        if line.startswith(HEADER_END):
            break
        key, sep, value = line.partition("\t")
        key, value = key.strip(), value.strip()
        if not sep or not re.fullmatch(r"(PR|ST):\w+", key) or value in ("", "-"):
            continue
        out[key] = f"{out[key]} {value}" if key in out else value
    return out


def extract_ids(text: str | None) -> dict[str, list[str]]:
    """Publication and grant ids in free text: DOIs (lower-cased, without Metabolomics
    Workbench's own 10.21228), PMIDs, PMCIDs, and raw NIH grant strings."""
    text = text or ""
    dois = {d.rstrip(".)]").lower() for d in DOI.findall(text)}
    return {
        "dois": sorted(d for d in dois if not d.startswith("10.21228/")),
        "pmids": sorted(set(PMID.findall(text))),
        "pmcids": sorted(set(PMCID.findall(text))),
        "grants": sorted(set(GRANT.findall(text))),
    }


@retry(3, 5)
async def summary(client: httpx.AsyncClient) -> list[dict[str, Any]]:
    r = await client.get(f"{BASE_URL}/study/study_id/ST/summary")
    r.raise_for_status()
    return list(r.json().values())


@retry(3, 5)
async def mwtab_header(client: httpx.AsyncClient, study_id: str) -> str:
    lines: list[str] = []
    async with client.stream("GET", f"{BASE_URL}/study/study_id/{study_id}/mwtab/txt") as r:
        r.raise_for_status()
        async for line in r.aiter_lines():
            if line.startswith(HEADER_END):
                break
            lines.append(line)
    return "\n".join(lines)
