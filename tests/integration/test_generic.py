import pytest
from typer.testing import CliRunner

from idlestop.cli import app
from idlestop.clock import FakeClock, RealClock
from idlestop.config import Config, save_config
from idlestop.gpu.mock import MockBackend, load_scenario
from idlestop.providers.generic import GenericProvider
from idlestop.providers.select import select_provider
from idlestop.testflow import noop_check


def test_generic_noop_never_executes_and_real_synthetic_command_runs_once(tmp_path):
    marker = tmp_path / "synthetic-marker"
    provider = GenericProvider(f"printf synthetic > '{marker}'")
    assert provider.detect() and "printf" not in provider.describe()
    assert provider.stop(dry=True).success and not marker.exists()
    provider.check_credentials()
    assert provider.stop().success and marker.read_text() == "synthetic"
    assert not provider.stop().success
    provider = GenericProvider("exit 7")
    provider.check_credentials()
    result = provider.stop()
    assert not result.success and not result.retryable


def test_generic_separate_termination_command_and_missing_command(tmp_path):
    config = Config(
        provider="generic",
        action={"mode": "terminate"},
        providers={
            "generic": {
                "stop_command": "synthetic-stop",
                "terminate_command": "synthetic-terminate",
            }
        },
    )
    provider = select_provider(config)
    assert provider.command == "synthetic-terminate"
    assert provider.stop(dry=True).success
    config.providers.generic.terminate_command = None
    assert not select_provider(config).check_credentials().success
    assert not GenericProvider(None).stop(dry=True).success


def test_generic_cancel_before_release_never_runs(tmp_path):
    marker = tmp_path / "synthetic-marker"
    provider = GenericProvider(f"touch '{marker}'")
    provider.check_credentials()
    provider.cancel()
    assert not provider.stop().success and not marker.exists()


@pytest.mark.parametrize("mode", ["stop", "terminate"])
def test_noop_executes_real_harmless_hook_but_neither_generic_action(tmp_path, mode):
    checkpoint = tmp_path / "synthetic-checkpoint"
    forbidden = tmp_path / "must-not-run"
    config = Config(
        provider="generic",
        action={
            "mode": mode,
            "pre_stop_hook": f"printf checkpoint > '{checkpoint}'",
            "full_machine_gpu_uuids": ["GPU-MOCK-0"],
        },
        providers={
            "generic": {
                "stop_command": f"touch '{forbidden}'",
                "terminate_command": f"touch '{forbidden}'",
            }
        },
    )
    provider = select_provider(config)
    backend = MockBackend(load_scenario("active_training"), FakeClock())
    try:
        assert noop_check(
            tmp_path, config, backend, provider, RealClock(), False, lambda *args: None
        )
        assert checkpoint.read_text() == "checkpoint" and not forbidden.exists()
    finally:
        backend.close()


def test_cli_test_stop_runs_harmless_hook_and_reports_skipped_countdown(tmp_path, monkeypatch):
    checkpoint = tmp_path / "synthetic-checkpoint"
    forbidden = tmp_path / "not-executed"
    config = Config(
        provider="generic",
        action={
            "pre_stop_hook": f"printf checkpoint > '{checkpoint}'",
            "full_machine_gpu_uuids": ["GPU-MOCK-0"],
        },
        providers={"generic": {"stop_command": f"touch '{forbidden}'"}},
    )
    save_config(tmp_path, config)
    monkeypatch.setattr(
        "idlestop.cli.real_backend",
        lambda: MockBackend(load_scenario("active_training"), FakeClock()),
    )
    result = CliRunner().invoke(app, ["test-stop", "--home", str(tmp_path)])
    assert result.exit_code == 0, result.exception
    assert "skipped in NOOP only" in result.output and "dry=True" in result.output
    assert checkpoint.exists() and not forbidden.exists()
