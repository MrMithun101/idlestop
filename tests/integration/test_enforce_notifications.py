from dataclasses import replace

from idlestop.clock import FakeClock
from idlestop.config import Config
from idlestop.daemon import Daemon
from idlestop.storage import Storage


class ImmediateDispatcher:
    def __init__(self):
        self.results = []

    def submit(self, attempt_id, notifier, message):
        self.results.append(replace(notifier.send(message), attempt_id=attempt_id))

    def drain(self):
        results, self.results = self.results, []
        return results

    def close(self):
        pass


def test_enforce_warning_stopping_acceptance_each_has_its_own_cooldown(
    tmp_path, fake_provider, inline_worker, monkeypatch, respx_mock
):
    monkeypatch.setenv("SYNTHETIC_TOPIC", "synthetic-not-a-real-topic")
    monkeypatch.setattr("idlestop.daemon.Dispatcher", ImmediateDispatcher)
    route = respx_mock.post("https://ntfy.sh/synthetic-not-a-real-topic").respond(200)
    config = Config(
        enforce=True,
        provider="runpod",
        price_per_hour=2,
        notify={"ntfy_topic_env": "SYNTHETIC_TOPIC", "notify_in_dry_run": False},
    )
    provider = fake_provider()
    Daemon(
        tmp_path,
        config,
        FakeClock(),
        mock="forgotten_jupyter",
        provider=provider,
        worker=inline_worker(),
    ).run(max_samples=1000, use_signals=False)
    assert provider.stops == [False] and route.call_count == 3
    messages = [call.request.content.decode() for call in route.calls]
    assert "Stopping in 10 min" in messages[0] and messages[0].startswith("$2.00/h estimated")
    assert messages[1].startswith("~$24.00 estimated capped savings")
    assert "shutdown and billing savings unconfirmed" in messages[2]
    db = Storage(tmp_path)
    rows = db.connection.execute(
        "SELECT kind,status FROM notification_attempts ORDER BY id"
    ).fetchall()
    assert [tuple(row) for row in rows] == [
        ("warning", "sent"),
        ("stopping", "sent"),
        ("accepted", "sent"),
    ]
    assert "synthetic-not-a-real-topic" not in (tmp_path / "events.jsonl").read_text()
    db.close()


def test_pause_cancels_warning_and_sends_distinct_cancelled_message(
    tmp_path, fake_provider, inline_worker, monkeypatch, respx_mock
):
    monkeypatch.setenv("SYNTHETIC_TOPIC", "synthetic-not-a-real-topic")
    monkeypatch.setattr("idlestop.daemon.Dispatcher", ImmediateDispatcher)
    route = respx_mock.post("https://ntfy.sh/synthetic-not-a-real-topic").respond(200)

    class PauseClock(FakeClock):
        inserted = False

        def sleep(self, seconds):
            super().sleep(seconds)
            if self.monotonic() >= 3010 and not self.inserted:
                db = Storage(tmp_path)
                db.request("pause", self.time(), 7200)
                db.close()
                self.inserted = True

    config = Config(
        enforce=True,
        provider="runpod",
        price_per_hour=2,
        notify={"ntfy_topic_env": "SYNTHETIC_TOPIC"},
    )
    provider = fake_provider()
    Daemon(
        tmp_path,
        config,
        PauseClock(),
        mock="forgotten_jupyter",
        provider=provider,
        worker=inline_worker(),
    ).run(max_samples=400, use_signals=False)
    assert not provider.stops and route.call_count == 2
    assert "cancelled" in route.calls[1].request.content.decode()
