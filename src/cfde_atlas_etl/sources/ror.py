"""ROR v2 affiliation matching client. Docs: https://ror.readme.io/docs/rest-api"""

from __future__ import annotations

import asyncio
from typing import Any

import httpx

BASE_URL = "https://api.ror.org/v2/organizations"
MAX_QUERY = 500  # long affiliation blobs only add noise
RETRIES = 4


def _display_name(org: dict[str, Any]) -> str | None:
    names = org.get("names") or []
    for n in names:
        if "ror_display" in (n.get("types") or []):
            return n.get("value")
    return names[0].get("value") if names else None


def _country(org: dict[str, Any]) -> str | None:
    for loc in org.get("locations") or []:
        name = (loc.get("geonames_details") or {}).get("country_name")
        if name:
            return name
    return None


def summarize(affiliation: str, payload: dict[str, Any]) -> dict[str, Any]:
    """One raw.ror_affiliation_match row from a ROR affiliation response."""
    items = payload.get("items") or []
    chosen = next((i for i in items if i.get("chosen")), None)
    top = items[0] if items else None
    org = (chosen or {}).get("organization") or {}
    return {
        "affiliation": affiliation,
        "chosen": chosen is not None,
        "ror_id": org.get("id"),
        "ror_name": _display_name(org) if chosen else None,
        "country": _country(org) if chosen else None,
        "score": chosen.get("score") if chosen else None,
        "top_ror_id": ((top or {}).get("organization") or {}).get("id"),
        "top_score": (top or {}).get("score"),
        "response": {"items": items[:3]},
    }


async def match(client: httpx.AsyncClient, affiliation: str) -> dict[str, Any]:
    for attempt in range(RETRIES):
        try:
            r = await client.get(BASE_URL, params={"affiliation": affiliation[:MAX_QUERY]})
            if r.status_code == 429 or r.status_code >= 500:
                raise httpx.HTTPStatusError("retryable", request=r.request, response=r)
            r.raise_for_status()
            return summarize(affiliation, r.json())
        except (httpx.TransportError, httpx.HTTPStatusError):
            if attempt == RETRIES - 1:
                raise
            await asyncio.sleep(5 * 2**attempt)
    raise AssertionError("unreachable")
