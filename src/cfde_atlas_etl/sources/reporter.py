"""NIH RePORTER v2 API client.

Generic paginator used by both projects and publications flows.

API docs: https://api.reporter.nih.gov/
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any, Literal

import httpx

BASE_URL = "https://api.reporter.nih.gov/v2"
PAGE_SIZE = 500
# RePORTER v2 hard-limits offset+limit < 14_999. That gives a max of ~29 pages
# at 500 each; cap at 28 to stay safely under the hard limit.
HARD_PAGE_LIMIT = 28

Endpoint = Literal["projects", "publications"]


async def search(
    endpoint: Endpoint,
    criteria: dict[str, Any],
    *,
    client: httpx.AsyncClient | None = None,
    include_fields: list[str] | None = None,
) -> AsyncIterator[dict[str, Any]]:
    """Page through every result for a RePORTER search.

    Yields one record per result. Caller drains the iterator. `include_fields`
    (RePORTER's PascalCase names, e.g. "CoreProjectNum") trims each record.

    Example:
        async for project in search("projects", {"opportunity_numbers": ["RFA-RM-24-006"]}):
            ...
    """
    url = f"{BASE_URL}/{endpoint}/search"
    own_client = client is None
    if client is None:
        client = httpx.AsyncClient(timeout=60.0)

    try:
        for page in range(HARD_PAGE_LIMIT):
            offset = page * PAGE_SIZE
            body: dict[str, Any] = {"criteria": criteria, "limit": PAGE_SIZE, "offset": offset}
            if include_fields:
                body["include_fields"] = include_fields
            response = await client.post(
                url,
                json=body,
                headers={"Accept": "application/json", "Content-Type": "application/json"},
            )
            # RePORTER returns 400 once offset+limit crosses its 14_999 hard cap.
            # Stop paginating instead of failing the whole search.
            if response.status_code == 400 and offset > 0:
                return
            response.raise_for_status()
            payload = response.json()
            results: list[dict[str, Any]] = payload.get("results") or []
            for record in results:
                yield record
            total = (payload.get("meta") or {}).get("total") or 0
            if offset + PAGE_SIZE >= total:
                return
    finally:
        if own_client:
            await client.aclose()


async def search_all(
    endpoint: Endpoint,
    criteria: dict[str, Any],
    *,
    client: httpx.AsyncClient | None = None,
    include_fields: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Convenience: materialize search() into a list."""
    return [
        r
        async for r in search(endpoint, criteria, client=client, include_fields=include_fields)
    ]
