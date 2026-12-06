import json
from dataclasses import replace

import pytest
from typer.testing import CliRunner

from idlestop.cli import app
from idlestop.clock import FakeClock
from idlestop.config import Config, load_config, save_config
from idlestop.daemon import Daemon
from idlestop.gpu.mock import MockBackend, load_scenario
from idlestop.storage import Storage

runner = CliRunner()
TOPIC = "test-topic-not-real"
SLACK = "https://hooks.slack.com/services/TFAKE/BFAKE/NOT_A_REAL_WEBHOOK"
DISCORD = "https://discord.com/api/webhooks/000000000000000001/NOT_A_REAL_WEBHOOK"


class ImmediateDispatcher:
    """Deterministic effects for fake-time accounting tests; worker has its own tests."""

    def __init__(self):
        self.results = []

    def submit(self, attempt_id, notifier, message):
        self.results.append(replace(notifier.send(message), attempt_id=attempt_id))

    def drain(self):
        results, self.results = self.results, []
        return results

    def close(self):
        pass


@pytest.mark.parametrize("status,expected", [(200, "sent"), (500, "failed")])
def test_daemon_notification_once_per_idle_period_and_report_survives_failure(
    tmp_path,
    monkeypatch,
    respx_mock,
    status,
    expected,
):
    monkeypatch.setattr("idlestop.daemon.Dispatcher", ImmediateDispatcher)
    monkeypatch.setenv("TEST_NTFY_TOPIC", TOPIC)
    route = respx_mock.post(f"https://ntfy.sh/{TOPIC}").respond(status)
    config = Config.model_validate(
        {"price_per_hour": 1.89, "notify": {"ntfy_topic_env": "TEST_NTFY_TOPIC"}}
    )
    save_config(tmp_path, config)
    clock = FakeClock(1_700_000_000)
    Daemon(tmp_path, config, clock, mock="forgotten_jupyter").run(
        max_samples=330, use_signals=False
    )
    assert route.call_count == 1
    message = route.calls[0].request.content.decode()
    assert message.startswith("$1.89/h estimated") and "rental cost ~$0.95" in message
    assert "qualified-idle waste ~$0.00" in message and "warn first" in message
    database = Storage(tmp_path)
    attempt = database.connection.execute("SELECT status FROM notification_attempts").fetchone()[0]
    assert attempt == expected
    assert database.connection.execute("SELECT COUNT(*) FROM idle_periods").fetchone()[0] == 1
    assert database.read_status()["state"] == "IDLE"
    assert TOPIC not in (tmp_path / "events.jsonl").read_text()
    database.close()
    result = runner.invoke(app, ["report", "--all", "--json", "--home", str(tmp_path)])
    assert result.exit_code == 0, result.exception
    data = json.loads(result.output)
    assert data["estimated_waste_dollars"] == "0.15"
    assert data["estimated_would_have_saved_dollars"] == "0.00"


def test_daemon_disabled_notifications_do_not_attempt_http(tmp_path, monkeypatch, respx_mock):
    monkeypatch.setenv("TEST_NTFY_TOPIC", TOPIC)
    config = Config.model_validate(
        {"notify": {"ntfy_topic_env": "TEST_NTFY_TOPIC", "notify_in_dry_run": False}}
    )
    Daemon(tmp_path, config, FakeClock(), mock="forgotten_jupyter").run(
        max_samples=310, use_signals=False
    )
    assert not respx_mock.calls
    database = Storage(tmp_path)
    assert (
        database.connection.execute("SELECT COUNT(*) FROM notification_attempts").fetchone()[0] == 0
    )
    database.close()


def test_all_three_channels_are_independent(tmp_path, monkeypatch, respx_mock):
    monkeypatch.setattr("idlestop.daemon.Dispatcher", ImmediateDispatcher)
    monkeypatch.setenv("TEST_NTFY_TOPIC", TOPIC)
    monkeypatch.setenv("TEST_SLACK", SLACK)
    monkeypatch.setenv("TEST_DISCORD", DISCORD)
    ntfy = respx_mock.post(f"https://ntfy.sh/{TOPIC}").respond(200)
    slack = respx_mock.post(SLACK).respond(403)
    discord = respx_mock.post(url__regex=r"https://discord\.com/api/webhooks/.*").respond(200)
    config = Config.model_validate(
        {
            "price_per_hour": 2,
            "notify": {
                "slack_webhook_env": "TEST_SLACK",
                "discord_webhook_env": "TEST_DISCORD",
                "ntfy_topic_env": "TEST_NTFY_TOPIC",
            },
        }
    )
    Daemon(tmp_path, config, FakeClock(), mock="forgotten_jupyter").run(
        max_samples=310, use_signals=False
    )
    assert ntfy.call_count == slack.call_count == discord.call_count == 1
    database = Storage(tmp_path)
    assert {
        r[0]: r[1]
        for r in database.connection.execute("SELECT channel,status FROM notification_attempts")
    } == {"slack": "failed", "discord": "sent", "ntfy": "sent"}
    database.close()


def test_cli_price_override_does_not_rewrite_config_and_is_not_per_gpu(tmp_path):
    config = Config(price_per_hour=9)
    save_config(tmp_path, config)
    clock = FakeClock(1_700_000_000)
    definition = load_scenario("forgotten_jupyter").model_copy(update={"gpus": 2})
    Daemon(tmp_path, config, clock, backend=MockBackend(definition, clock), price=2).run(
        max_samples=310, use_signals=False
    )
    assert load_config(tmp_path).price_per_hour == 9
    database = Storage(tmp_path)
    row = database.current_idle()
    assert row is None  # final heartbeat closes the period
    snapshot = database.connection.execute(
        "SELECT price_per_hour,price_metadata FROM idle_periods"
    ).fetchone()
    assert snapshot[0] == "2" and "CLI --price" in snapshot[1]
    database.close()
    report = runner.invoke(app, ["report", "--all", "--json", "--home", str(tmp_path)])
    assert json.loads(report.output)["estimated_waste_dollars"] == "0.05"


def test_init_wizard_sends_mocked_ntfy_test_without_storing_topic(
    tmp_path, monkeypatch, respx_mock
):
    monkeypatch.setenv("TEST_NTFY_TOPIC", TOPIC)
    route = respx_mock.post(f"https://ntfy.sh/{TOPIC}").respond(200)
    result = runner.invoke(
        app, ["init", "--home", str(tmp_path)], input="2.50\nntfy\nTEST_NTFY_TOPIC\n\n"
    )
    assert result.exit_code == 0, result.exception
    assert route.called and "$2.50/h estimated" in route.calls[0].request.content.decode()
    assert "ntfy: accepted" in " ".join(result.output.split())
    assert TOPIC not in result.output and TOPIC not in (tmp_path / "config.yaml").read_text()
    assert load_config(tmp_path).notify.ntfy_topic_env == "TEST_NTFY_TOPIC"
    assert runner.invoke(app, ["init", "--home", str(tmp_path), "--yes"]).exit_code == 2
    assert route.call_count == 1  # overwrite refusal must not send another test


def test_init_failed_test_saves_config_and_doctor_retests_only_on_request(
    tmp_path, monkeypatch, respx_mock
):
    monkeypatch.setenv("TEST_NTFY_TOPIC", TOPIC)
    route = respx_mock.post(f"https://ntfy.sh/{TOPIC}").respond(503)
    args = [
        "init",
        "--yes",
        "--price",
        "2",
        "--ntfy-topic-env",
        "TEST_NTFY_TOPIC",
        "--home",
        str(tmp_path),
    ]
    result = runner.invoke(app, args)
    assert result.exit_code == 1 and (tmp_path / "config.yaml").exists()
    assert TOPIC not in result.output
    result = runner.invoke(app, ["doctor", "--mock", "active_training", "--home", str(tmp_path)])
    assert result.exit_code == 0 and route.call_count == 1
    route.respond(200)
    result = runner.invoke(
        app, ["doctor", "--mock", "active_training", "--test-notification", "--home", str(tmp_path)]
    )
    assert result.exit_code == 0 and route.call_count == 2


def test_reports_are_json_and_ranges_are_mutually_exclusive(tmp_path):
    result = runner.invoke(app, ["report", "--all", "--json", "--home", str(tmp_path)])
    assert result.exit_code == 0
    assert (
        json.loads(result.output)["idle_period_count"] == 0
        and not tmp_path.joinpath("idlestop.db").exists()
    )
    result = runner.invoke(app, ["report", "--today", "--week", "--home", str(tmp_path)])
    assert result.exit_code == 2 and "only one" in result.output
    for price in ("-1", "nan", "inf"):
        assert (
            runner.invoke(app, ["report", "--price", price, "--home", str(tmp_path)]).exit_code == 2
        )


def test_cost_demo_is_offline_even_with_configured_notification_env(
    tmp_path, monkeypatch, respx_mock
):
    monkeypatch.setenv("TEST_NTFY_TOPIC", TOPIC)
    save_config(tmp_path, Config.model_validate({"notify": {"ntfy_topic_env": "TEST_NTFY_TOPIC"}}))
    result = runner.invoke(app, ["demo", "--seconds", "0", "--price", "2", "--home", str(tmp_path)])
    assert result.exit_code == 0, result.exception
    normalized = " ".join(result.output.split())
    assert "waste: $15.00" in normalized and "would-have-saved: $14.67" in normalized
    assert not respx_mock.calls
    assert not tmp_path.joinpath("idlestop.db").exists()
