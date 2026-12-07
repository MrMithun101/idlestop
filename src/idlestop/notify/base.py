"""Secret-safe HTTP delivery and a bounded worker that cannot block sampling."""

from __future__ import annotations

import logging
import os
import queue
import threading
from contextvars import ContextVar
from dataclasses import dataclass, replace
from typing import Protocol
from urllib.parse import urlsplit

from idlestop.config import NotifyConfig
from idlestop.cost import PriceQuote, dollars, usd
from idlestop.network import ResponseBodyError, read_response_body

_SENDING: ContextVar[bool] = ContextVar("idlestop_notification_http", default=False)


class _WireFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        # HTTPX logs full URLs; HTTPCore may log response headers or exceptions.
        # Suppress wire logs only inside our own request context, not other clients.
        # https://www.python-httpx.org/logging/ (verified 2026-12-06)
        return not _SENDING.get()


_FILTER = _WireFilter()


def _suppress_wire_logs() -> None:
    for name in ["httpx", "httpcore", *list(logging.Logger.manager.loggerDict)]:
        if name == "httpx" or name == "httpcore" or name.startswith(("httpx.", "httpcore.")):
            logger = logging.getLogger(name)
            if _FILTER not in logger.filters:
                logger.addFilter(_FILTER)


@dataclass(frozen=True)
class Delivery:
    channel: str
    success: bool
    detail: str
    attempt_id: int = 0


class Notifier(Protocol):
    name: str

    def send(self, message: str) -> Delivery: ...


def endpoint(
    value: str, allowed_hosts: set[str] | None = None, allow_loopback_http: bool = False
) -> str:
    parsed = urlsplit(value)
    loopback = parsed.hostname in {"localhost", "127.0.0.1", "::1"}
    secure = parsed.scheme == "https" or (
        allow_loopback_http and loopback and parsed.scheme == "http"
    )
    if not secure or not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
        raise ValueError("invalid notification endpoint")
    if allowed_hosts is not None and parsed.hostname not in allowed_hosts:
        raise ValueError("unexpected webhook host")
    return value


class HttpNotifier:
    name: str

    def __init__(self, env_name: str) -> None:
        self.env_name = env_name

    def request(
        self, value: str, message: str
    ) -> tuple[str, dict[str, object] | None, bytes | None]:
        raise NotImplementedError

    def send(self, message: str) -> Delivery:
        value = os.environ.get(self.env_name)
        if not value:
            return Delivery(self.name, False, "missing_environment")
        try:
            url, payload, content = self.request(value, message[:1500])
        except ValueError:
            return Delivery(self.name, False, "invalid_endpoint")
        # Lazy import: an unconfigured daemon does not load an HTTP stack.
        import httpx

        token = _SENDING.set(True)
        try:
            # Per-operation inactivity timeouts, not an absolute wall-clock deadline.
            # https://www.python-httpx.org/advanced/timeouts/
            # No redirect, proxy discovery, automatic retries, or unbounded response body.
            with httpx.Client(timeout=3.0, follow_redirects=False, trust_env=False) as client:
                _suppress_wire_logs()
                with client.stream(
                    "POST",
                    url,
                    json=payload,
                    content=content,
                    headers={
                        "Content-Type": "text/plain; charset=utf-8",
                        "Title": "idlestop",
                    }
                    if content is not None
                    else None,
                ) as response:
                    if not 200 <= response.status_code < 300:
                        return Delivery(self.name, False, f"http_status_{response.status_code}")
                    if self.name == "slack":
                        body = read_response_body(response, 4096)
                        if body.strip() != b"ok":
                            return Delivery(self.name, False, "invalid_response")
                    return Delivery(self.name, True, "accepted")
        except ResponseBodyError as error:
            return Delivery(
                self.name,
                False,
                "body_read_timeout" if error.reason == "timeout" else "invalid_response",
            )
        except httpx.TimeoutException:
            return Delivery(self.name, False, "timeout")
        except httpx.HTTPError:
            return Delivery(self.name, False, "transport_error")
        except Exception:
            # Exception text, HTTP response bodies and endpoint values may contain secrets.
            return Delivery(self.name, False, "internal_error")
        finally:
            _SENDING.reset(token)


def configured(config: NotifyConfig) -> list[Notifier]:
    from idlestop.notify.discord import DiscordNotifier
    from idlestop.notify.ntfy import NtfyNotifier
    from idlestop.notify.slack import SlackNotifier

    result: list[Notifier] = []
    if config.slack_webhook_env:
        result.append(SlackNotifier(config.slack_webhook_env))
    if config.discord_webhook_env:
        result.append(DiscordNotifier(config.discord_webhook_env))
    if config.ntfy_topic_env:
        result.append(NtfyNotifier(config.ntfy_topic_env, config.ntfy_base_url))
    return result


def idle_message(
    price: PriceQuote, idle_minutes: float, qualified_seconds: float, cancel_window: float
) -> str:
    if price.hourly is None:
        lead = "Price unknown; set --price or price_per_hour"
        cost = ""
    else:
        lead = f"${usd(price.hourly)}/h estimated"
        cost = (
            f"Observed-window rental cost ~${usd(dollars(idle_minutes * 60, price.hourly))}; "
            f"qualified-idle waste ~${usd(dollars(qualified_seconds, price.hourly))}. "
        )
    return (
        f"{lead} | idlestop (dry run): GPU idle {idle_minutes:.1f} min on {price.provider}. "
        f"{cost}Enforce would warn first with a {cancel_window / 60:g} min cancel window. "
        "No machine action. Run idlestop pause 2h to suppress monitoring actions."
    )


class Dispatcher:
    """One daemon worker, at most three queued messages; bounded shutdown wait."""

    def __init__(self) -> None:
        self.work: queue.Queue[tuple[int, Notifier, str] | None] = queue.Queue(maxsize=3)
        self.results: queue.Queue[Delivery] = queue.Queue()
        self.closing = threading.Event()
        self.thread = threading.Thread(target=self._run, name="idlestop-notify", daemon=True)
        self.thread.start()

    def submit(self, attempt_id: int, notifier: Notifier, message: str) -> None:
        try:
            self.work.put_nowait((attempt_id, notifier, message))
        except queue.Full:
            self.results.put(Delivery(notifier.name, False, "queue_full", attempt_id))

    def drain(self) -> list[Delivery]:
        results = []
        while True:
            try:
                results.append(self.results.get_nowait())
            except queue.Empty:
                return results

    def _run(self) -> None:
        while not self.closing.is_set():
            work = self.work.get()
            if work is None:
                return
            attempt_id, notifier, message = work
            if self.closing.is_set():
                self.results.put(Delivery(notifier.name, False, "shutdown_before_send", attempt_id))
                return
            try:
                result = notifier.send(message)
            except Exception:
                result = Delivery(notifier.name, False, "internal_error")
            self.results.put(replace(result, attempt_id=attempt_id))

    def close(self) -> None:
        self.closing.set()
        while True:
            try:
                work = self.work.get_nowait()
            except queue.Empty:
                break
            if work is not None:
                attempt_id, notifier, _ = work
                self.results.put(Delivery(notifier.name, False, "shutdown_before_send", attempt_id))
        self.work.put_nowait(None)
        self.thread.join(timeout=1.0)
