import json
import socket

import pytest
from typer.testing import CliRunner

from idlestop import __version__
from idlestop.cli import app
from idlestop.config import load_config

runner = CliRunner()


def test_help_version_and_commands():
    assert __version__ in runner.invoke(app, ["--version"]).output
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    for command in (
        "init",
        "start",
        "stop",
        "status",
        "pause",
        "resume",
        "cancel",
        "logs",
        "demo",
        "doctor",
        "test-stop",
        "report",
    ):
        assert command in result.output


def test_init_is_dry_and_never_overwrites(tmp_path):
    result = runner.invoke(app, ["--home", str(tmp_path), "init", "--yes"])
    assert result.exit_code == 0 and "DRY RUN" in result.output
    assert not load_config(tmp_path).enforce
    assert runner.invoke(app, ["init", "--home", str(tmp_path), "--yes"]).exit_code == 2


def test_init_price_and_runpod_hint(tmp_path, monkeypatch):
    monkeypatch.setenv("RUNPOD_POD_ID", "test-pod")
    result = runner.invoke(app, ["init", "--home", str(tmp_path)], input="2.50\nnone\n\n")
    assert result.exit_code == 0 and "/workspace/.idlestop" in result.output
    assert load_config(tmp_path).price_per_hour == 2.5
    assert load_config(tmp_path).provider == "runpod"
    result = runner.invoke(app, ["init", "--home", str(tmp_path / "bad")], input="-1\n")
    assert result.exit_code == 2


@pytest.mark.parametrize(
    "arguments",
    [["--enforce", "--mock", "forgotten_jupyter"], ["--i-understand-terminate-deletes-data"]],
)
def test_start_refuses_unsafe_enforcement_arguments(tmp_path, arguments):
    result = runner.invoke(app, ["start", "--home", str(tmp_path), *arguments])
    assert result.exit_code == 2 and (
        "mock telemetry" in result.output or "action.mode" in result.output
    )
    assert not (tmp_path / "idlestop.pid").exists()


def test_config_error_names_field_without_echoing_secret(tmp_path):
    (tmp_path / "config.yaml").write_text("notify:\n  slack_webhook_env: secret://do-not-print\n")
    result = runner.invoke(app, ["start", "--home", str(tmp_path)])
    assert result.exit_code == 2 and "notify.slack_webhook_env" in result.output
    assert "secret://do-not-print" not in result.output
    (tmp_path / "config.yaml").write_text("not: [valid")
    assert runner.invoke(app, ["start", "--home", str(tmp_path)]).exit_code == 2


def test_stopped_status_controls_and_empty_logs(tmp_path):
    for args in (["status"], ["stop"], ["pause", "2h"], ["resume"]):
        result = runner.invoke(app, [*args, "--home", str(tmp_path)])
        assert result.exit_code == 1
    result = runner.invoke(app, ["status", "--json", "--home", str(tmp_path)])
    assert json.loads(result.output) == {"running": False}
    assert runner.invoke(app, ["pause", "bad", "--home", str(tmp_path)]).exit_code == 2
    assert "No events" in runner.invoke(app, ["logs", "--home", str(tmp_path)]).output


def test_demo_uses_no_network_or_home_and_detects_forgotten_pod(tmp_path, monkeypatch):
    def no_network(*args, **kwargs):
        raise AssertionError("Network attempted")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    result = runner.invoke(app, ["demo", "--seconds", "0", "--home", str(tmp_path / "unused")])
    assert result.exit_code == 0, result.exception
    assert "ACTIVE → IDLE" in result.output and "No machine was stopped" in result.output
    assert not (tmp_path / "unused").exists()
    assert runner.invoke(app, ["demo", "unknown", "--seconds", "0"]).exit_code == 2


def test_doctor_mock_has_no_network(tmp_path):
    result = runner.invoke(app, ["doctor", "--mock", "active_training", "--home", str(tmp_path)])
    assert result.exit_code == 0 and "Configuration valid" in result.output
    normalized = " ".join(result.output.split())
    assert "No network calls" in normalized and "coverage is unverified" in normalized


def test_logs_tail_and_partial_lines(tmp_path):
    event = {"ts": 123, "from_state": "ACTIVE", "to_state": "IDLE", "reason": "test reason"}
    (tmp_path / "events.jsonl").write_text(json.dumps(event) + "\n" + "broken\n")
    result = runner.invoke(app, ["logs", "-n", "1", "--home", str(tmp_path)])
    assert result.exit_code == 0 and "incomplete event" in result.output
    result = runner.invoke(app, ["logs", "-n", "2", "--home", str(tmp_path)])
    assert "test reason" in result.output
