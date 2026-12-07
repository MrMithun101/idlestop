"""Deterministic elapsed-time streams; no real network or sleeping."""

import time

import httpx
import pytest

from idlestop.notify.slack import SlackNotifier
from idlestop.providers.base import ProviderError, request_json
from idlestop.providers.gcp import AuthRequest


@pytest.mark.parametrize("kind", ["provider", "gcp_auth", "slack"])
def test_trickling_body_fails_closed_and_closes_stream(kind, monkeypatch, respx_mock):
    elapsed = [0.0]
    closed = []
    monkeypatch.setattr(time, "monotonic", lambda: elapsed[0])

    class Trickle(httpx.SyncByteStream):
        def __iter__(self):
            chunks = [b"o", b"k", b" "] if kind == "slack" else [b'{"ok":', b"true", b"}"]
            for chunk in chunks:
                elapsed[0] += 1
                yield chunk

        def close(self):
            closed.append(True)

    url = "https://example.invalid/synthetic-body"
    if kind == "slack":
        url = "https://hooks.slack.com/services/TFAKE/BFAKE/SYNTHETIC"
        monkeypatch.setenv("SYNTHETIC_WEBHOOK", url)
        respx_mock.post(url).respond(200, stream=Trickle())
        result = SlackNotifier("SYNTHETIC_WEBHOOK").send("test")
        assert not result.success and result.detail == "body_read_timeout"
    else:
        respx_mock.get(url).respond(200, stream=Trickle())
        with pytest.raises(ProviderError, match="body.*timeout"):
            if kind == "provider":
                request_json("GET", url, {})
            else:
                AuthRequest()(url)
    assert closed and elapsed[0] == 3
    assert len(respx_mock.calls) == 1


@pytest.mark.parametrize("kind", ["provider", "gcp_auth", "slack"])
def test_slow_final_eof_is_not_an_accepted_body(kind, monkeypatch, respx_mock):
    elapsed = [0.0]
    monkeypatch.setattr(time, "monotonic", lambda: elapsed[0])

    class SlowEof(httpx.SyncByteStream):
        def __iter__(self):
            yield b"ok" if kind == "slack" else b"{}"
            elapsed[0] += 4

    if kind == "slack":
        url = "https://hooks.slack.com/services/TFAKE/BFAKE/SYNTHETIC"
        monkeypatch.setenv("SYNTHETIC_WEBHOOK", url)
        respx_mock.post(url).respond(200, stream=SlowEof())
        assert SlackNotifier("SYNTHETIC_WEBHOOK").send("test").detail == "body_read_timeout"
    else:
        url = "https://example.invalid/synthetic-body"
        respx_mock.get(url).respond(200, stream=SlowEof())
        with pytest.raises(ProviderError, match="body.*timeout"):
            request_json("GET", url, {}) if kind == "provider" else AuthRequest()(url)


@pytest.mark.parametrize("kind", ["provider", "gcp_auth", "slack"])
def test_valid_body_just_inside_budget_still_succeeds(kind, monkeypatch, respx_mock):
    elapsed = [0.0]
    monkeypatch.setattr(time, "monotonic", lambda: elapsed[0])

    class Progress(httpx.SyncByteStream):
        def __iter__(self):
            for chunk in [b"o", b"k", b" "] if kind == "slack" else [b'{"ok":', b"true", b"}"]:
                elapsed[0] += 0.99
                yield chunk

    if kind == "slack":
        url = "https://hooks.slack.com/services/TFAKE/BFAKE/SYNTHETIC"
        monkeypatch.setenv("SYNTHETIC_WEBHOOK", url)
        respx_mock.post(url).respond(200, stream=Progress())
        assert SlackNotifier("SYNTHETIC_WEBHOOK").send("test").success
    else:
        url = "https://example.invalid/synthetic-body"
        respx_mock.get(url).respond(200, stream=Progress())
        if kind == "provider":
            assert request_json("GET", url, {}) == (200, {"ok": True})
        else:
            assert AuthRequest()(url).data == b'{"ok":true}'


def test_auth_body_size_still_bounded(respx_mock):
    url = "https://example.invalid/synthetic-auth"
    respx_mock.get(url).respond(200, content=b"x" * (1_048_576 + 1))
    with pytest.raises(ProviderError, match="auth_response_too_large"):
        AuthRequest()(url)
