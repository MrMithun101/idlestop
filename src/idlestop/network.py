"""Keep credential-bearing library wire logs out of application logs."""

from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import httpx

_QUIET: ContextVar[bool] = ContextVar("idlestop_private_network", default=False)
_PREFIXES = ("httpx", "httpcore", "botocore", "boto3", "urllib3", "google.auth", "requests")


class _WireFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        return not _QUIET.get()


_FILTER = _WireFilter()


class ResponseBodyError(RuntimeError):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def read_response_body(response: httpx.Response, limit: int, budget: float = 3.0) -> bytes:
    """Bound decoded bytes and elapsed body progress, including a slow final EOF.

    HTTPX's read timeout limits inactivity per chunk, not total response time:
    https://www.python-httpx.org/advanced/timeouts/ (checked 2026-12-07).
    This clock check runs between chunks; it cannot interrupt DNS, headers or a
    socket read already in progress. Callers retain their inactivity timeouts.
    """
    deadline = time.monotonic() + budget
    body = bytearray()
    for chunk in response.iter_bytes():
        if time.monotonic() >= deadline:
            raise ResponseBodyError("timeout")
        if len(body) + len(chunk) > limit:
            raise ResponseBodyError("size")
        body.extend(chunk)
    if time.monotonic() >= deadline:
        raise ResponseBodyError("timeout")
    return bytes(body)


@contextmanager
def private_network() -> Iterator[None]:
    # HTTPX logs URLs; SDK DEBUG logging can include signed requests/tokens.
    # https://www.python-httpx.org/logging/ (verified 2026-12-06)
    for name in [*_PREFIXES, *list(logging.Logger.manager.loggerDict)]:
        if any(name == prefix or name.startswith(prefix + ".") for prefix in _PREFIXES):
            logger = logging.getLogger(name)
            if _FILTER not in logger.filters:
                logger.addFilter(_FILTER)
    # Handler filters also cover SDK child loggers created during the request.
    for logger in [
        logging.getLogger(),
        *[
            item
            for item in logging.Logger.manager.loggerDict.values()
            if isinstance(item, logging.Logger)
        ],
    ]:
        for handler in logger.handlers:
            if _FILTER not in handler.filters:
                handler.addFilter(_FILTER)
    token = _QUIET.set(True)
    try:
        yield
    finally:
        _QUIET.reset(token)
