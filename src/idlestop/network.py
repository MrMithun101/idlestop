"""Keep credential-bearing library wire logs out of application logs."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

_QUIET: ContextVar[bool] = ContextVar("idlestop_private_network", default=False)
_PREFIXES = ("httpx", "httpcore", "botocore", "boto3", "urllib3", "google.auth", "requests")


class _WireFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        return not _QUIET.get()


_FILTER = _WireFilter()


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
