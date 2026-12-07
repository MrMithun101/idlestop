import pytest

from idlestop.config import Config
from idlestop.daemon import validate_start


def test_dry_default_and_termination_requires_both_config_and_exact_ack():
    assert not validate_start(Config())
    assert validate_start(Config(), enforce=True)
    config = Config(provider="runpod", action={"mode": "terminate"})
    with pytest.raises(ValueError, match="requires --i-understand"):
        validate_start(config, enforce=True)
    assert validate_start(config, enforce=True, terminate_ack=True)
    assert not validate_start(config, terminate_ack=True)  # Ack alone is not enforcement.
    with pytest.raises(ValueError, match="requires action.mode"):
        validate_start(Config(), terminate_ack=True)


def test_mock_cannot_authorize_real_actions_and_unsupported_provider_blocks():
    with pytest.raises(ValueError, match="mock telemetry"):
        validate_start(Config(), enforce=True, mock="forgotten_jupyter")
    with pytest.raises(ValueError, match="requires runpod"):
        validate_start(Config(provider="none"), enforce=True)
    assert validate_start(Config(provider="vast"), enforce=True)
    with pytest.raises(ValueError, match="requires --i-understand"):
        validate_start(Config(provider="vast", action={"mode": "terminate"}), enforce=True)
