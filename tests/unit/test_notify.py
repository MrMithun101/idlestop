"""Every endpoint/topic below is an intentionally fake HTTP-mocked fixture."""

import json
import logging
import threading
import time
from decimal import Decimal

import httpx
import pytest

from idlestop.config import NotifyConfig
from idlestop.cost import PriceQuote
from idlestop.notify.base import Delivery, Dispatcher, configured, idle_message
from idlestop.notify.discord import DiscordNotifier
from idlestop.notify.ntfy import NtfyNotifier
from idlestop.notify.slack import SlackNotifier

SLACK = "https://hooks.slack.com/services/TFAKE/BFAKE/NOT_A_REAL_WEBHOOK"
DISCORD = "https://discord.com/api/webhooks/000000000000000001/NOT_A_REAL_WEBHOOK"
TOPIC = "test-topic-not-real"


def test_slack_request_and_acknowledgement(respx_mock, monkeypatch, caplog):
    monkeypatch.setenv("TEST_SLACK_URL", SLACK)
    caplog.set_level(logging.DEBUG)
    route = respx_mock.post(SLACK).respond(200, text="ok")
    result = SlackNotifier("TEST_SLACK_URL").send("$2.00/h estimated | test")
    assert result.success and result.detail == "accepted"
    assert json.loads(route.calls[0].request.content) == {"text": "$2.00/h estimated | test"}
    assert SLACK not in caplog.text and "NOT_A_REAL_WEBHOOK" not in caplog.text
    respx_mock.get("https://example.invalid/ordinary").respond(200)
    httpx.get("https://example.invalid/ordinary")
    assert "example.invalid/ordinary" in caplog.text  # unrelated clients keep their logging


def test_discord_wait_and_thread_query_preserved(respx_mock, monkeypatch):
    monkeypatch.setenv("TEST_DISCORD_URL", DISCORD + "?thread_id=17")
    route = respx_mock.post(url__regex=r"https://discord\.com/api/webhooks/.*").respond(
        200, json={"id": "1"}
    )
    assert DiscordNotifier("TEST_DISCORD_URL").send("test").success
    request = route.calls[0].request
    assert request.url.params["wait"] == "true" and request.url.params["thread_id"] == "17"
    assert json.loads(request.content) == {"content": "test", "allowed_mentions": {"parse": []}}


def test_ntfy_posts_utf8_to_only_configured_topic(respx_mock, monkeypatch, caplog):
    monkeypatch.setenv("TEST_NTFY_TOPIC", TOPIC)
    route = respx_mock.post(f"https://ntfy.sh/{TOPIC}").respond(200, json={"event": "message"})
    caplog.set_level(logging.DEBUG)
    result = NtfyNotifier("TEST_NTFY_TOPIC").send("$1.10 estimated — idle 💤")
    assert result.success
    assert route.calls[0].request.content == "$1.10 estimated — idle 💤".encode()
    assert "text/plain" in route.calls[0].request.headers["content-type"]
    assert route.calls[0].request.headers["title"] == "idlestop dry run"
    assert TOPIC not in caplog.text


@pytest.mark.parametrize("status", [301, 400, 401, 403, 404, 429, 500])
def test_http_errors_are_safe_nonfatal_and_never_retried(respx_mock, monkeypatch, caplog, status):
    monkeypatch.setenv("TEST_NTFY_TOPIC", TOPIC)
    caplog.set_level(logging.DEBUG)
    route = respx_mock.post(f"https://ntfy.sh/{TOPIC}").respond(
        status, text=f"do-not-log {TOPIC}", headers={"Location": "https://example.invalid/redirect"}
    )
    result = NtfyNotifier("TEST_NTFY_TOPIC").send("test")
    assert not result.success and result.detail == f"http_status_{status}"
    assert route.call_count == 1 and TOPIC not in caplog.text
    assert "do-not-log" not in repr(result)


def test_timeout_transport_and_unexpected_failures_do_not_leak(respx_mock, monkeypatch, caplog):
    monkeypatch.setenv("TEST_SLACK_URL", SLACK)
    caplog.set_level(logging.DEBUG)
    route = respx_mock.post(SLACK)
    for exception, detail in [
        (httpx.ReadTimeout(SLACK), "timeout"),
        (httpx.ConnectError(SLACK), "transport_error"),
        (RuntimeError(SLACK), "internal_error"),
    ]:
        route.mock(side_effect=exception)
        result = SlackNotifier("TEST_SLACK_URL").send("test")
        assert not result.success and result.detail == detail
        assert SLACK not in repr(result) and SLACK not in caplog.text


def test_invalid_slack_ack_and_oversized_response(respx_mock, monkeypatch):
    monkeypatch.setenv("TEST_SLACK_URL", SLACK)
    route = respx_mock.post(SLACK).respond(200, text="not ok")
    assert SlackNotifier("TEST_SLACK_URL").send("test").detail == "invalid_response"
    route.respond(200, text="x" * 5000)
    assert SlackNotifier("TEST_SLACK_URL").send("test").detail == "invalid_response"


@pytest.mark.parametrize("value", ["bad/topic", "topic?query", "topic#fragment", "x" * 65])
def test_bad_ntfy_topic_causes_no_http(respx_mock, monkeypatch, value):
    monkeypatch.setenv("TEST_NTFY_TOPIC", value)
    assert NtfyNotifier("TEST_NTFY_TOPIC").send("test").detail == "invalid_endpoint"
    assert not respx_mock.calls


@pytest.mark.parametrize(
    "value",
    [
        "http://hooks.slack.com/services/fake",
        "https://example.invalid/services/fake",
        "https://u:p@hooks.slack.com/services/fake",
        SLACK + "#fragment",
    ],
)
def test_bad_webhook_url_is_not_sent(respx_mock, monkeypatch, value):
    monkeypatch.setenv("TEST_SLACK_URL", value)
    assert SlackNotifier("TEST_SLACK_URL").send("test").detail == "invalid_endpoint"
    assert not respx_mock.calls


def test_missing_env_and_unconfigured_channels_make_no_requests(respx_mock, monkeypatch):
    monkeypatch.delenv("MISSING_NOTIFY_ENV", raising=False)
    assert SlackNotifier("MISSING_NOTIFY_ENV").send("test").detail == "missing_environment"
    assert configured(NotifyConfig()) == [] and not respx_mock.calls
    config = NotifyConfig(slack_webhook_env="S", discord_webhook_env="D", ntfy_topic_env="N")
    assert [n.name for n in configured(config)] == ["slack", "discord", "ntfy"]


def test_explicit_loopback_http_only_for_local_ntfy(respx_mock, monkeypatch):
    monkeypatch.setenv("TEST_NTFY_TOPIC", TOPIC)
    route = respx_mock.post(f"http://127.0.0.1:9999/{TOPIC}").respond(200)
    assert NtfyNotifier("TEST_NTFY_TOPIC", "http://127.0.0.1:9999").send("test").success
    assert route.called
    assert (
        NtfyNotifier("TEST_NTFY_TOPIC", "http://example.invalid").send("test").detail
        == "invalid_endpoint"
    )


def test_message_leads_with_estimated_dollars_and_separates_rental_from_waste():
    body = idle_message(PriceQuote(Decimal("2.19"), "runpod", "test"), 30, 0, 600)
    assert body.startswith("$2.19/h estimated")
    assert "rental cost ~$1.10" in body and "waste ~$0.00" in body
    assert "warn first" in body and "No machine action" in body
    unknown = idle_message(PriceQuote(None, "none", "unknown"), 30, 0, 600)
    assert "$" not in unknown and "Price unknown" in unknown


def test_dispatcher_is_bounded_nonblocking_and_drops_queued_work_on_shutdown():
    entered = threading.Event()
    release = threading.Event()

    class Slow:
        name = "ntfy"

        def send(self, message):
            entered.set()
            release.wait(5)
            return Delivery(self.name, True, "accepted")

    dispatcher = Dispatcher()
    dispatcher.submit(1, Slow(), "test")
    assert entered.wait(1)
    for i in range(2, 10):
        dispatcher.submit(i, Slow(), "test")
    assert dispatcher.work.qsize() == 3
    start = time.monotonic()
    dispatcher.close()
    assert time.monotonic() - start < 2
    release.set()
    dispatcher.thread.join(timeout=1)
    outcomes = dispatcher.drain()
    assert len(outcomes) == 9
    assert sum(o.detail == "queue_full" for o in outcomes) == 5
    assert sum(o.detail == "shutdown_before_send" for o in outcomes) == 3


def test_worker_survives_notifier_exception():
    done = threading.Event()

    class Broken:
        name = "slack"

        def send(self, message):
            done.set()
            raise RuntimeError("private exception text")

    dispatcher = Dispatcher()
    dispatcher.submit(7, Broken(), "test")
    assert done.wait(1)
    dispatcher.close()
    assert dispatcher.drain() == [Delivery("slack", False, "internal_error", 7)]
