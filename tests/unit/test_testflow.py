from dataclasses import replace

import pytest

from idlestop.clock import FakeClock
from idlestop.config import Config
from idlestop.gpu.mock import MockBackend, load_scenario
from idlestop.hooks import CommandResult
from idlestop.host import HostReading
from idlestop.storage import Storage
from idlestop.testflow import noop_check


@pytest.mark.parametrize("wait", [False, True])
def test_noop_calls_only_dry_provider_and_supports_explicit_wait_policy(
    tmp_path, fake_provider, wait
):
    clock = FakeClock()
    backend = MockBackend(load_scenario("active_training"), clock)
    provider = fake_provider()
    messages = []
    config = Config(provider="runpod", action={"cancel_window": 1})
    assert noop_check(
        tmp_path,
        config,
        backend,
        provider,
        clock,
        wait,
        lambda message, ok: messages.append((message, ok)),
    )
    assert provider.stops == [True]
    assert clock.monotonic() >= 1 if wait else clock.monotonic() == 0
    db = Storage(tmp_path)
    assert not db.connection.execute("SELECT * FROM stop_actions").fetchall()
    assert not db.connection.execute("SELECT * FROM idle_periods").fetchall()
    db.close()
    assert any("no provider mutation" in message for message, ok in messages)


def test_noop_inventory_mismatch_aborts_before_hook_or_dry_call(
    tmp_path, fake_provider, monkeypatch
):
    provider = fake_provider()
    provider.count = 2
    monkeypatch.setattr(
        "idlestop.testflow.Command",
        lambda *args: (_ for _ in ()).throw(AssertionError("hook must not run")),
    )
    clock = FakeClock()
    config = Config(provider="runpod", action={"pre_stop_hook": "synthetic-hook"})
    assert not noop_check(
        tmp_path,
        config,
        MockBackend(load_scenario("active_training"), clock),
        provider,
        clock,
        False,
        lambda *args: None,
    )
    assert not provider.stops


@pytest.mark.parametrize(
    "invalid", ["zero_memory", "overused_memory", "process_visibility", "host_visibility"]
)
def test_noop_unknown_telemetry_or_required_visibility_aborts_before_hook(
    tmp_path, fake_provider, monkeypatch, invalid
):
    clock = FakeClock()
    source = MockBackend(load_scenario("active_training"), clock)

    class Backend:
        def sample(self, ts):
            reading = source.sample(ts)
            if invalid == "process_visibility":
                return replace(reading, process_visibility=False)
            if invalid == "host_visibility":
                return reading
            gpu = reading.samples[0]
            gpu = (
                replace(gpu, mem_total_mb=0)
                if invalid == "zero_memory"
                else replace(gpu, mem_used_mb=gpu.mem_total_mb + 1)
            )
            return replace(reading, samples=[gpu])

    monkeypatch.setattr(
        "idlestop.testflow.Command",
        lambda *args: (_ for _ in ()).throw(AssertionError("hook must not run")),
    )
    if invalid == "host_visibility":
        monkeypatch.setattr(
            "idlestop.host.HostCollector.collect", lambda *args: HostReading(None, False, False)
        )
    provider = fake_provider()
    config = Config(
        detection={"keepalive_processes": ["required-process"]},
        action={"pre_stop_hook": "synthetic-hook"},
    )
    assert not noop_check(tmp_path, config, Backend(), provider, clock, False, lambda *args: None)
    assert not provider.stops


def test_noop_verified_process_visibility_does_not_require_idle_or_network_window(
    tmp_path, fake_provider, monkeypatch
):
    monkeypatch.setattr(
        "idlestop.host.HostCollector.collect", lambda *args: HostReading(None, False, True)
    )
    clock = FakeClock()
    provider = fake_provider()
    assert noop_check(
        tmp_path,
        Config(detection={"keepalive_processes": ["required-process"]}),
        MockBackend(load_scenario("active_training"), clock),
        provider,
        clock,
        False,
        lambda *args: None,
    )
    assert provider.stops == [True]


@pytest.mark.parametrize("failure", ["abort", "continue"])
def test_noop_real_hook_step_reports_failure_and_honors_config(
    tmp_path, fake_provider, monkeypatch, failure
):
    class Hook:
        def __init__(self, *args):
            pass

        def poll(self, now):
            return CommandResult(False, "synthetic_failure", "already-redacted-output", "")

        def close(self):
            pass

    monkeypatch.setattr("idlestop.testflow.Command", Hook)
    config = Config(
        provider="runpod", action={"pre_stop_hook": "synthetic-hook", "on_hook_failure": failure}
    )
    clock = FakeClock()
    provider = fake_provider()
    assert not noop_check(
        tmp_path,
        config,
        MockBackend(load_scenario("active_training"), clock),
        provider,
        clock,
        False,
        lambda *args: None,
    )
    assert provider.stops == ([True] if failure == "continue" else [])
    assert "already-redacted-output" in (tmp_path / "events.jsonl").read_text()


def test_noop_can_be_cancelled_before_hook(tmp_path, fake_provider):
    clock = FakeClock()
    provider = fake_provider()

    def report(message, ok):
        if "NOOP test warning" in message:
            db = Storage(tmp_path)
            db.request("cancel", clock.time())
            db.close()

    assert not noop_check(
        tmp_path,
        Config(provider="runpod"),
        MockBackend(load_scenario("active_training"), clock),
        provider,
        clock,
        False,
        report,
    )
    assert not provider.stops
