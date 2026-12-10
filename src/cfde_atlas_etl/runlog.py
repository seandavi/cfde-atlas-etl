"""Flow run logging and retries, without a workflow engine (#105).

Flows are plain async functions. ``@flow`` adds a JSON start event and end event on
stderr (journald -> ClickHouse picks them up); ``@retry`` replaces Prefect's
``retries=`` / ``retry_delay_seconds=``.

End event fields: ``flow``, ``status`` (ok|failed), ``rows`` (per target table where
the flow declares ``tables``; else the flow's dict-of-int result, if any), ``elapsed_s``,
``error``. Every other log line emitted while a flow runs carries its ``flow`` too.
"""

from __future__ import annotations

import asyncio
import contextvars
import functools
import json
import logging
import random
import sys
import time
from collections.abc import Callable, Coroutine
from datetime import UTC, datetime
from typing import Any, ParamSpec, TypeVar

P = ParamSpec("P")
R = TypeVar("R")

_flow: contextvars.ContextVar[str | None] = contextvars.ContextVar("flow", default=None)
_STD = set(vars(logging.makeLogRecord({}))) | {"message", "asctime"}
logger = logging.getLogger("cfde_atlas_etl.flow")


class JsonFormatter(logging.Formatter):
    """One JSON object per line: ts, level, logger, flow, msg, any ``extra=`` fields."""

    def format(self, record: logging.LogRecord) -> str:
        out: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "flow": _flow.get(),
            "msg": record.getMessage(),
        }
        out.update({k: v for k, v in vars(record).items() if k not in _STD})
        if record.exc_info:
            out["exc"] = self.formatException(record.exc_info)
        return json.dumps(out, default=str)


def setup_logging(level: int = logging.INFO) -> None:
    """JSON lines on stderr from the root logger. Idempotent."""
    root = logging.getLogger()
    if any(isinstance(h.formatter, JsonFormatter) for h in root.handlers):
        return
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JsonFormatter())
    root.addHandler(handler)
    root.setLevel(level)
    for noisy in ("httpx", "httpcore"):  # one INFO line per request otherwise
        logging.getLogger(noisy).setLevel(logging.WARNING)


def _rows(result: Any, tables: tuple[str, ...]) -> Any:
    if tables:
        vals = result if isinstance(result, tuple) else (result,)
        if len(vals) == len(tables) and all(isinstance(v, int) for v in vals):
            return dict(zip(tables, vals, strict=True))
    if isinstance(result, dict) and all(isinstance(v, int) for v in result.values()):
        return result
    return None


def flow(
    name: str, *, tables: tuple[str, ...] = ()
) -> Callable[[Callable[P, Coroutine[Any, Any, R]]], Callable[P, Coroutine[Any, Any, R]]]:
    """Log a start and an end event around an async flow; re-raise its error."""

    def deco(fn: Callable[P, Coroutine[Any, Any, R]]) -> Callable[P, Coroutine[Any, Any, R]]:
        @functools.wraps(fn)
        async def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            setup_logging()
            token = _flow.set(name)
            t0 = time.monotonic()
            logger.info("flow start", extra={"event": "start", "status": "running"})
            try:
                result = await fn(*args, **kwargs)
            except BaseException as exc:
                logger.error(
                    "flow end",
                    extra={
                        "event": "end",
                        "status": "failed",
                        "rows": None,
                        "elapsed_s": round(time.monotonic() - t0, 3),
                        "error": f"{type(exc).__name__}: {exc}",
                    },
                )
                raise
            else:
                logger.info(
                    "flow end",
                    extra={
                        "event": "end",
                        "status": "ok",
                        "rows": _rows(result, tables),
                        "elapsed_s": round(time.monotonic() - t0, 3),
                        "error": None,
                    },
                )
                return result
            finally:
                _flow.reset(token)

        return wrapper

    return deco


def _retryable(exc: Exception) -> bool:
    """False for HTTP client errors that won't change on retry (4xx except 408 and 429)."""
    code = getattr(getattr(exc, "response", None), "status_code", None)
    return not (isinstance(code, int) and 400 <= code < 500 and code not in (408, 429))


def retry(
    retries: int, delay_s: float
) -> Callable[[Callable[P, Coroutine[Any, Any, R]]], Callable[P, Coroutine[Any, Any, R]]]:
    """Retry an async function ``retries`` times: delay_s * 2**attempt, plus up to 10% jitter.

    HTTP client errors (4xx other than 408/429) are raised at once: a 404 stays a 404.
    """

    def deco(fn: Callable[P, Coroutine[Any, Any, R]]) -> Callable[P, Coroutine[Any, Any, R]]:
        @functools.wraps(fn)
        async def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            for attempt in range(retries + 1):
                try:
                    return await fn(*args, **kwargs)
                except Exception as exc:
                    if attempt == retries or not _retryable(exc):
                        raise
                    wait = delay_s * 2**attempt * (1 + random.random() / 10)
                    logging.getLogger(fn.__module__).warning(
                        "%s failed (%s: %s); retry %d/%d in %.0fs",
                        fn.__name__,
                        type(exc).__name__,
                        exc,
                        attempt + 1,
                        retries,
                        wait,
                    )
                    await asyncio.sleep(wait)
            raise AssertionError("unreachable")

        return wrapper

    return deco
