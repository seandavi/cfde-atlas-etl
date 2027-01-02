"""Tests for the GA source. All network mocked; auth bypassed."""

from __future__ import annotations

from datetime import date, timedelta

import httpx
import pytest
from pytest_httpx import HTTPXMock

from cfde_atlas_etl.flows.ga import returning_daily
from cfde_atlas_etl.sources.google_analytics import (
    DATA_API_BASE,
    report_request,
    run_report,
)


def test_report_request_serializes_dimensions_metrics_dates() -> None:
    body = report_request(
        dimensions=["date"],
        metrics=["screenPageViews", "totalUsers"],
        date_range=("2026-01-01", "2026-05-22"),
        limit=100,
        order_by_metric="screenPageViews",
    )
    assert body["dimensions"] == [{"name": "date"}]
    assert body["metrics"] == [{"name": "screenPageViews"}, {"name": "totalUsers"}]
    assert body["dateRanges"] == [{"startDate": "2026-01-01", "endDate": "2026-05-22"}]
    assert body["limit"] == 100
    assert body["orderBys"][0]["metric"]["metricName"] == "screenPageViews"


@pytest.mark.asyncio
async def test_run_report_posts_with_bearer_token(httpx_mock: HTTPXMock) -> None:
    property_id = "123456789"
    url = f"{DATA_API_BASE}/properties/{property_id}:runReport"
    httpx_mock.add_response(
        method="POST",
        url=url,
        json={
            "rows": [
                {
                    "dimensionValues": [{"value": "20260501"}],
                    "metricValues": [
                        {"value": "42"},
                        {"value": "10"},
                        {"value": "5"},
                        {"value": "12.5"},
                    ],
                }
            ]
        },
    )

    body = report_request(
        dimensions=["date"],
        metrics=["screenPageViews", "totalUsers", "sessions", "averageSessionDuration"],
        date_range=("2026-04-01", "2026-05-22"),
    )

    async with httpx.AsyncClient(timeout=5.0) as client:
        result = await run_report(property_id, body, token="fake-token", client=client)

    assert result["rows"][0]["metricValues"][0]["value"] == "42"
    sent = httpx_mock.get_requests()[0]
    assert sent.headers["Authorization"] == "Bearer fake-token"


def test_returning_daily_flags_spikes() -> None:
    start = date(2026, 1, 1)
    users = [10] * 30 + [51, 50, 10]  # day 31 is over 5x the median of 10, day 32 is exactly 5x
    users[5] = 0  # GA leaves out a day without returning users
    rows = [
        {
            "dimensionValues": [{"value": f"{start + timedelta(days=i):%Y%m%d}"}, {"value": kind}],
            "metricValues": [{"value": str(n)}],
        }
        for i, u in enumerate(users)
        for kind, n in (("new", 999), ("returning", u))
        if n
    ]
    days = returning_daily({"rows": rows}, end=start + timedelta(days=34))
    assert [d[1] for d in days] == [*users, 0, 0]  # filled up to `end`
    assert [d[0] for d in days if d[3]] == [date(2026, 1, 31)]
    assert days[27][2] is None and days[28][2] == 10.0

    small = [{**r, "metricValues": [{"value": "1"}]} for r in rows]
    small[-1] = {**small[-1], "metricValues": [{"value": "19"}]}  # 19x the median, under the floor
    assert not any(d[3] for d in returning_daily({"rows": small}, end=start + timedelta(days=32)))
    assert returning_daily({}, end=start) == []
