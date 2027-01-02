"""Flow: Google Analytics reports per property.

Properties are loaded from raw/manual-ga-properties.yaml (we cannot direct DCC
teams, so the access-granted set is curated). For each property we run a fixed
catalog of GA4 Data API runReport calls and land each response into
raw.ga_reports.

A property without service-account access yields 403 from the Data API; the
flow logs that and continues, so one missing DCC does not block the others.

Returning users per day (#149) are a separate pull: full history, staged as fetched
(source `ga_returning_users`), then raw.ga_returning_daily with a spike flag.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date, timedelta
from pathlib import Path
from statistics import median
from typing import Any

import httpx
import psycopg
import yaml

from cfde_atlas_etl.config import get_settings
from cfde_atlas_etl.models.ga import GaProperty, GaReport
from cfde_atlas_etl.runlog import flow, retry
from cfde_atlas_etl.sinks.postgres import upsert_raw_ga_properties, upsert_raw_ga_reports
from cfde_atlas_etl.sources.google_analytics import _access_token, report_request, run_report
from cfde_atlas_etl.staging import stage

logger = logging.getLogger(__name__)

PROPERTIES_PATH = Path("raw/manual-ga-properties.yaml")
DEFAULT_LOOKBACK_DAYS = 365

GA4_EPOCH = date(2015, 8, 14)  # the earliest startDate the Data API accepts
SPIKE_WINDOW_DAYS = 28
SPIKE_RATIO = 5
SPIKE_FLOOR = 20  # a site with a median of 0-3 returning users a day would flag ordinary days

REPORT_CATALOG: dict[str, dict[str, Any]] = {
    "over_time": {
        "dimensions": ["date"],
        "metrics": [
            "screenPageViews",
            "totalUsers",
            "sessions",
            "averageSessionDuration",
            "engagementRate",
            "newUsers",
        ],
    },
    "top_pages": {
        "dimensions": ["pagePath", "pageTitle"],
        "metrics": ["screenPageViews", "totalUsers", "averageSessionDuration"],
        "limit": 500,
        "order_by_metric": "screenPageViews",
    },
    "top_countries": {
        "dimensions": ["country"],
        "metrics": ["totalUsers", "screenPageViews"],
        "limit": 250,
    },
    "top_regions": {"dimensions": ["region"], "metrics": ["totalUsers"], "limit": 250},
    "top_cities": {"dimensions": ["city"], "metrics": ["totalUsers"], "limit": 250},
    "top_continents": {"dimensions": ["continent"], "metrics": ["totalUsers"]},
    "top_languages": {"dimensions": ["language"], "metrics": ["totalUsers"], "limit": 100},
    "top_devices": {"dimensions": ["deviceCategory"], "metrics": ["totalUsers"]},
    "top_oses": {"dimensions": ["operatingSystem"], "metrics": ["totalUsers"]},
    "traffic_sources": {
        "dimensions": ["sessionDefaultChannelGroup", "sessionSource", "sessionMedium"],
        "metrics": ["sessions", "totalUsers"],
        "limit": 500,
    },
    "top_referrers": {"dimensions": ["pageReferrer"], "metrics": ["sessions"], "limit": 250},
    "top_search_terms": {"dimensions": ["searchTerm"], "metrics": ["eventCount"], "limit": 250},
    "events_by_name": {
        "dimensions": ["eventName"],
        "metrics": ["eventCount", "totalUsers"],
        "limit": 250,
    },
}


def load_properties_yaml(path: Path = PROPERTIES_PATH) -> list[GaProperty]:
    if not path.exists():
        return []
    payload: dict[str, Any] = yaml.safe_load(path.read_text()) or {}
    raw = payload.get("properties") or []
    return [GaProperty.model_validate(r) for r in raw]


async def write_properties(records: list[GaProperty]) -> int:
    return await upsert_raw_ga_properties(records)


@retry(2, 15)
async def fetch_property_reports(
    prop: GaProperty,
    *,
    token: str,
    client: httpx.AsyncClient,
    period_start: date,
    period_end: date,
) -> list[GaReport]:
    out: list[GaReport] = []
    for kind, spec in REPORT_CATALOG.items():
        body = report_request(
            dimensions=spec["dimensions"],
            metrics=spec["metrics"],
            date_range=(period_start.isoformat(), period_end.isoformat()),
            limit=spec.get("limit"),
            order_by_metric=spec.get("order_by_metric"),
        )
        try:
            response = await run_report(prop.property_id, body, token=token, client=client)
        except httpx.HTTPStatusError as exc:
            logger.warning(
                "GA report %s on property %s failed: %s — skipping",
                kind,
                prop.property_id,
                exc.response.status_code,
            )
            continue
        out.append(
            GaReport(
                property_id=prop.property_id,
                report_kind=kind,
                period_start=period_start,
                period_end=period_end,
                response=response,
            )
        )
    return out


async def write_reports(records: list[GaReport]) -> int:
    return await upsert_raw_ga_reports(records)


def returning_daily(
    response: dict[str, Any], end: date
) -> list[tuple[date, int, float | None, bool]]:
    """(date, returning users, trailing median, spike) for each day from the first data to `end`.

    A day GA omits had none. Spike: more than SPIKE_RATIO times the median of the
    SPIKE_WINDOW_DAYS days before it, and at least SPIKE_FLOOR. Never in the first window.
    ponytail: a run of spikes longer than half the window becomes the new median and stops being
    flagged; compare with a longer baseline if such an event shows up.
    """
    by_day: dict[date, int] = {}
    for row in response.get("rows", []):
        day, kind = (d["value"] for d in row["dimensionValues"])
        n = int(row["metricValues"][0]["value"])
        by_day[date.fromisoformat(day)] = by_day.get(date.fromisoformat(day), 0) + (
            n if kind == "returning" else 0
        )
    if not by_day:
        return []
    start = min(by_day)
    days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    users = [by_day.get(d, 0) for d in days]
    out = []
    for i, (day, n) in enumerate(zip(days, users, strict=True)):
        base = float(median(users[i - SPIKE_WINDOW_DAYS : i])) if i >= SPIKE_WINDOW_DAYS else None
        out.append((day, n, base, base is not None and n >= SPIKE_FLOOR and n > SPIKE_RATIO * base))
    return out


async def load_returning_users(
    properties: list[GaProperty], *, token: str, client: httpx.AsyncClient
) -> int:
    """Stage and load daily returning users. A property that can't be read keeps its last rows."""
    end = date.today() - timedelta(days=1)
    body = report_request(
        dimensions=["date", "newVsReturning"],
        metrics=["activeUsers"],
        date_range=(GA4_EPOCH.isoformat(), end.isoformat()),
        limit=100_000,
    )
    fetch = retry(2, 15)(run_report)
    responses: dict[str, dict[str, Any]] = {}
    for p in properties:
        try:
            responses[p.property_id] = await fetch(p.property_id, body, token=token, client=client)
        except httpx.HTTPError as exc:
            logger.warning("GA returning users of property %s failed: %s", p.property_id, exc)
    with stage("ga_returning_users", meta={"request": body}) as run:
        run.write_ndjson(
            "reports", ({"property_id": p, "response": r} for p, r in responses.items())
        )
    rows = [(p, *day) for p, r in responses.items() for day in returning_daily(r, end)]
    async with (
        await psycopg.AsyncConnection.connect(get_settings().database_url) as conn,
        conn.cursor() as cur,
    ):
        await cur.execute(
            "DELETE FROM raw.ga_returning_daily "
            "WHERE property_id = ANY(%s) OR property_id <> ALL(%s)",
            (list(responses), [p.property_id for p in properties]),
        )
        async with cur.copy(
            "COPY raw.ga_returning_daily "
            "(property_id, event_date, returning_users, trailing_median, is_spike) FROM STDIN"
        ) as copy:
            for row in rows:
                await copy.write_row(row)
    return len(rows)


@flow("load-ga", tables=("raw.ga_reports", "raw.ga_returning_daily"))
async def load_ga(lookback_days: int = DEFAULT_LOOKBACK_DAYS) -> tuple[int, int]:
    properties = load_properties_yaml()
    if not properties:
        logger.warning("No GA properties configured in %s — skipping flow", PROPERTIES_PATH)
        return 0, 0

    await write_properties(properties)
    logger.info("Wrote %d GA properties to raw.ga_properties", len(properties))

    token = _access_token()
    period_end = date.today()
    period_start = period_end - timedelta(days=lookback_days)

    async with httpx.AsyncClient(timeout=60.0) as client:
        per_property: list[list[GaReport]] = await asyncio.gather(
            *(
                fetch_property_reports(
                    p, token=token, client=client, period_start=period_start, period_end=period_end
                )
                for p in properties
            )
        )
        flattened: list[GaReport] = [r for batch in per_property for r in batch]
        written = await write_reports(flattened)
        logger.info("Upserted %d GA report rows", written)
        days = await load_returning_users(properties, token=token, client=client)
        logger.info("Loaded %d days of returning users", days)
    return written, days


if __name__ == "__main__":
    asyncio.run(load_ga())
