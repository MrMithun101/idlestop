from pathlib import Path

import pytest
from pydantic import ValidationError

from idlestop.clock import FakeClock
from idlestop.config import Config, load_config, parse_duration, resolve_home, save_config


@pytest.mark.parametrize(
    "value, seconds", [("10s", 10), ("30m", 1800), ("2h", 7200), ("0.5s", 0.5), (10, 10)]
)
def test_duration(value, seconds):
    assert parse_duration(value) == seconds


@pytest.mark.parametrize(
    "value", ["", "3d", "-1s", "0m", 0, -2, True, None, float("inf"), float("nan")]
)
def test_invalid_duration(value):
    with pytest.raises(ValueError):
        parse_duration(value)


@pytest.mark.parametrize(
    "data, field",
    [
        ({"mystery": 1}, "mystery"),
        ({"price_per_hour": -1}, "price_per_hour"),
        ({"price_per_hour": float("nan")}, "price_per_hour"),
        ({"provider": "fiction"}, "provider"),
        ({"detection": {"gpu_util_threshold": 101}}, "detection.gpu_util_threshold"),
        ({"detection": {"keepalive_processes": ["["]}}, "detection.keepalive_processes"),
        ({"detection": {"keepalive_processes": ["x" * 257]}}, "detection.keepalive_processes"),
        ({"detection": {"sample_interval": "0s"}}, "detection.sample_interval"),
        (
            {"notify": {"slack_webhook_env": "https://example.invalid/secret"}},
            "notify.slack_webhook_env",
        ),
        ({"notify": {"slack_webhook": "value"}}, "notify.slack_webhook"),
        ({"providers": {"runpod": {"api_key_env": "not a name"}}}, "providers.runpod.api_key_env"),
    ],
)
def test_validation_points_to_field(data, field):
    with pytest.raises(ValidationError) as caught:
        Config.model_validate(data)
    assert field in [".".join(str(p) for p in e["loc"]) for e in caught.value.errors()]


def test_window_bounds():
    with pytest.raises(ValidationError, match="idle_window"):
        Config.model_validate({"detection": {"idle_window": "1s"}})


def test_roundtrip_and_no_overwrite(tmp_path):
    config = Config()
    save_config(tmp_path, config)
    assert load_config(tmp_path) == config
    assert not load_config(tmp_path).enforce
    with pytest.raises(FileExistsError):
        save_config(tmp_path, config)
    assert load_config(tmp_path / "missing") == Config()
    (tmp_path / "config.yaml").write_text("")
    assert load_config(tmp_path) == Config()


def test_home_precedence(monkeypatch, tmp_path):
    monkeypatch.setenv("IDLESTOP_HOME", str(tmp_path))
    assert resolve_home() == tmp_path
    assert resolve_home(Path("/tmp/override")) == Path("/tmp/override").resolve()


def test_fake_clock():
    clock = FakeClock(100)
    clock.sleep(10)
    assert clock.time() == 110 and clock.monotonic() == 10
    clock.wall -= 1000
    assert clock.monotonic() == 10
    with pytest.raises(ValueError):
        clock.sleep(-1)


@pytest.mark.parametrize(
    "url",
    [
        "http://example.invalid",
        "https://user:fake@example.invalid",
        "https://ntfy.sh?topic=fake",
        "https://ntfy.sh#fragment",
    ],
)
def test_notification_base_url_cannot_carry_credentials_or_queries(url):
    with pytest.raises(ValidationError):
        Config.model_validate({"notify": {"ntfy_base_url": url}})
    assert Config.model_validate({"notify": {"ntfy_base_url": "http://127.0.0.1:9876"}})
