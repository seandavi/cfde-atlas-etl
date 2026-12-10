"""runlog: retry counts and the flow start/end JSON events (#105)."""

from __future__ import annotations

import io
import json
import logging

import pytest

from cfde_atlas_etl import runlog


async def test_retry_counts(monkeypatch: pytest.MonkeyPatch) -> None:
    waits: list[float] = []

    async def no_sleep(s: float) -> None:
        waits.append(s)

    monkeypatch.setattr(runlog.asyncio, "sleep", no_sleep)
    calls = 0

    @runlog.retry(2, 10)
    async def flaky() -> int:
        nonlocal calls
        calls += 1
        if calls < 3:
            raise ValueError("boom")
        return calls

    assert await flaky() == 3
    assert 10 <= waits[0] <= 11 and 20 <= waits[1] <= 22

    calls = -10

    with pytest.raises(ValueError):
        await flaky()
    assert calls == -7  # 1 try + 2 retries


async def test_flow_events() -> None:
    @runlog.flow("demo", tables=("raw.a", "raw.b"))
    async def demo() -> tuple[int, int]:
        logging.getLogger("x").info("inside")
        return 3, 4

    @runlog.flow("bad")
    async def bad() -> None:
        raise RuntimeError("nope")

    buf = io.StringIO()
    handler = logging.StreamHandler(buf)
    handler.setFormatter(runlog.JsonFormatter())
    root = logging.getLogger()
    root.addHandler(handler)
    level, root.level = root.level, logging.INFO
    try:
        assert await demo() == (3, 4)
        with pytest.raises(RuntimeError):
            await bad()
    finally:
        root.removeHandler(handler)
        root.setLevel(level)
    lines = [json.loads(x) for x in buf.getvalue().splitlines()]
    assert [x["flow"] for x in lines] == ["demo", "demo", "demo", "bad", "bad"]
    assert lines[1]["msg"] == "inside"
    end = [x for x in lines if x.get("event") == "end"]
    assert end[0]["status"] == "ok" and end[0]["rows"] == {"raw.a": 3, "raw.b": 4}
    assert end[1]["status"] == "failed" and end[1]["error"] == "RuntimeError: nope"
    assert all(isinstance(x["elapsed_s"], float) for x in end)


def test_retry_does_not_retry_http_client_errors():
    import asyncio
    import contextlib

    import httpx

    from cfde_atlas_etl.runlog import retry

    calls = {"n": 0}

    @retry(3, 0.01)
    async def fetch(code: int) -> None:
        calls["n"] += 1
        req = httpx.Request("GET", "https://example.org")
        raise httpx.HTTPStatusError("x", request=req, response=httpx.Response(code, request=req))

    for code, expected in [(404, 1), (403, 1), (429, 4), (503, 4)]:
        calls["n"] = 0
        with contextlib.suppress(httpx.HTTPStatusError):
            asyncio.run(fetch(code))
        assert calls["n"] == expected, (code, calls["n"])
