"""Pinned local targets and categorical provider outcomes, never raw API bodies."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Protocol

from idlestop.network import ResponseBodyError, private_network, read_response_body


@dataclass(frozen=True)
class CheckResult:
    success: bool
    detail: str
    gpu_count: int | None = None
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class StopResult:
    success: bool
    detail: str
    retryable: bool = False
    confirmed: bool = False


class Provider(Protocol):
    name: str

    def detect(self) -> bool: ...
    def describe(self) -> str: ...
    def check_credentials(self) -> CheckResult: ...
    def stop(self, dry: bool = False) -> StopResult: ...


class ProviderError(RuntimeError):
    def __init__(self, detail: str, retryable: bool = False) -> None:
        super().__init__(detail)
        self.detail = detail
        self.retryable = retryable


def identifier(value: str, pattern: str = r"[A-Za-z0-9_-]{1,128}") -> str:
    if not re.fullmatch(pattern, value):
        raise ProviderError("invalid_local_identity")
    return value


def request_json(
    method: str,
    url: str,
    headers: dict[str, str],
    payload: dict[str, object] | None = None,
    timeout: float = 3.0,
) -> tuple[int, dict[str, object]]:
    import httpx

    try:
        with private_network():
            with httpx.Client(timeout=timeout, trust_env=False, follow_redirects=False) as client:
                with client.stream(method, url, headers=headers, json=payload) as response:
                    code = response.status_code
                    if not 200 <= code < 300:
                        raise ProviderError(
                            f"http_status_{code}", code in (408, 409, 429) or code >= 500
                        )
                    data = read_response_body(response, 1_048_576)
                    result: object = json.loads(data) if data else {}
                    if not isinstance(result, dict):
                        raise ProviderError("invalid_response")
                    return code, result
    except ResponseBodyError as error:
        raise ProviderError(
            "response_body_timeout_delivery_unknown"
            if error.reason == "timeout"
            else "response_too_large",
            error.reason == "timeout",
        ) from None
    except httpx.TimeoutException:
        raise ProviderError("timeout_delivery_unknown", True) from None
    except httpx.HTTPError:
        raise ProviderError("transport_delivery_unknown", True) from None
    except (ValueError, TypeError):
        raise ProviderError("invalid_response") from None


class NoProvider:
    name = "none"

    def detect(self) -> bool:
        return False

    def describe(self) -> str:
        return "No local provider selected; dry run only"

    def check_credentials(self) -> CheckResult:
        return CheckResult(False, "no_provider")

    def stop(self, dry: bool = False) -> StopResult:
        return StopResult(False, "no_provider")
