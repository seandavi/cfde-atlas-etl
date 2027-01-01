"""DRC link check: URL parsing and HTTP outcomes. No network."""

from __future__ import annotations

import datetime as dt

import httpx
import pytest

from cfde_atlas_etl.flows import drc_links
from cfde_atlas_etl.flows.drc_links import check, parse_file_url

S3 = "https://cfde-drc.s3.amazonaws.com"


def test_parse_file_url() -> None:
    p = parse_file_url(f"{S3}/Kids%20First/C2M2/2024-01-02/x.zip", "C2M2")
    assert (p["program"], p["asset_type"], p["file_date"]) == (
        "Kids First",
        "C2M2",
        dt.date(2024, 1, 2),
    )
    assert parse_file_url(f"{S3}/KidsFirst/C2M2/2024-99-02/x.zip", "C2M2")["file_date"] is None
    p = parse_file_url(f"{S3}/ERCC/KG/2023-10-26/a.edges.csv", "KG Assertions")
    assert (p["program"], p["asset_type"]) == ("ExRNA", "KG Edges")
    assert parse_file_url(f"{S3}/geo_project/C2M2/x.zip", "C2M2")["program"] is None
    p = parse_file_url("https://https://s3.amazonaws.com/b/LINCS/XMT/2022-12-13/x.gmt", "XMT")
    assert (p["host"], p["program"]) == ("s3.amazonaws.com", "LINCS")


async def test_check_outcomes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(drc_links, "RETRY_WAIT_S", 0)

    def handler(req: httpx.Request) -> httpx.Response:
        match req.url.path, req.method:
            case "/ok", _:
                return httpx.Response(200, headers={"content-length": "7"})
            case "/nohead", "GET":
                return httpx.Response(206, headers={"content-range": "bytes 0-0/99"}, content=b"x")
            case "/nohead", _:
                return httpx.Response(404)
            case "/gone", _:
                return httpx.Response(404)
            case "/denied", _:
                return httpx.Response(403)
        raise httpx.ConnectError("no route")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
        got = {
            p: await check(c, f"https://x.org/{p}") for p in ("ok", "nohead", "gone", "denied", "x")
        }
        bad = await check(c, "https://https://x.org/ok")
        template = await check(c, "https://x.org/gene/{gene.symbol}")
    assert {k: v["outcome"] for k, v in got.items()} == {
        "ok": "resolvable",
        "nohead": "resolvable",
        "gone": "not_found",
        "denied": "access_denied",
        "x": "error",
    }
    assert (got["ok"]["content_length"], got["nohead"]["content_length"]) == (7, 99)
    assert (bad["outcome"], template["outcome"]) == ("malformed_url", "template")
