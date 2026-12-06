from idlestop.config import Config
from idlestop.providers.generic import GenericProvider
from idlestop.providers.select import select_provider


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
