import json
from dataclasses import replace
from decimal import Decimal

import pytest

from idlestop.clock import FakeClock
from idlestop.config import Config
from idlestop.cost import PriceQuote
from idlestop.detector import Detection
from idlestop.enforcement import Enforcement
from idlestop.hooks import CommandResult
from idlestop.providers.base import CheckResult, StopResult
from idlestop.storage import Storage

IDLE = Detection(True, True, True, "idle", 1800, 1, 0, 0)
QUOTE = PriceQuote(Decimal("2"), "runpod", "synthetic")


def setup(tmp_path, fake_provider, inline_worker, config=None):
    db = Storage(tmp_path)
    clock = FakeClock()
    provider = fake_provider()
    engine = Enforcement(
        config or Config(enforce=True), provider, db, clock, None, [], inline_worker()
    )
    return engine, clock, provider, db


def tick(engine, clock, at, detection=IDLE, cancelled=False):
    clock.sleep(at - clock.monotonic())
    engine.tick(detection, ["GPU-0"], QUOTE, cancelled)


def test_full_flow_rechecks_after_hook_and_preflight_before_dispatch(
    tmp_path, fake_provider, inline_worker
):
    engine, clock, provider, db = setup(tmp_path, fake_provider, inline_worker)
    try:
        tick(engine, clock, 0)
        assert engine.state.value == "WARNING" and not provider.stops
        edges = [
            (event["from_state"], event["to_state"])
            for event in map(json.loads, (tmp_path / "events.jsonl").read_text().splitlines())
        ]
        assert ("ACTIVE", "IDLE") in edges and ("IDLE", "WARNING") in edges
        assert db.connection.execute("SELECT COUNT(*) FROM idle_periods").fetchone()[0] == 1
        tick(engine, clock, 599)
        assert engine.state.value == "WARNING"
        tick(engine, clock, 600)
        assert engine.state.value == "STOPPING" and not provider.stops
        tick(engine, clock, 601)
        assert provider.checks == 2 and not provider.stops
        tick(engine, clock, 602)
        assert not provider.stops
        tick(engine, clock, 603)
        assert provider.stops == [False]
        tick(engine, clock, 604)
        assert engine.state.value == "STOPPED"
        tick(engine, clock, 10000)
        assert provider.stops == [False]
        action = db.stop_estimates(0, clock.time())[0]
        assert action["status"] == "accepted"
    finally:
        engine.close()
        db.close()


@pytest.mark.parametrize("at", [100, 600, 601, 602, 603])
@pytest.mark.parametrize("cause", ["activity", "unknown", "cancel"])
def test_any_pending_stage_cancels_without_stop(tmp_path, fake_provider, inline_worker, at, cause):
    engine, clock, provider, db = setup(tmp_path, fake_provider, inline_worker)
    tick(engine, clock, 0)
    for step in (600, 601, 602):
        if step < at:
            tick(engine, clock, step)
    detection = (
        replace(IDLE, current_idle=False, reason="activity") if cause == "activity" else IDLE
    )
    if cause == "unknown":
        detection = replace(IDLE, current_idle=False, known=False, reason="unknown")
    tick(engine, clock, at, detection, cause == "cancel")
    assert engine.state.value == "ACTIVE" and engine.reset_required
    assert not provider.stops
    engine.close()
    db.close()


def test_control_arriving_after_sample_is_drained_before_dispatch(
    tmp_path, fake_provider, inline_worker
):
    engine, clock, provider, db = setup(tmp_path, fake_provider, inline_worker)
    for step in (0, 600, 601, 602):
        tick(engine, clock, step)
    db.request("pause", clock.time(), 7200)
    tick(engine, clock, 603)
    assert not provider.stops and engine.state.value == "ACTIVE"
    engine.close()
    db.close()


def test_retry_exhaustion_and_activity_during_retry(tmp_path, fake_provider, inline_worker):
    engine, clock, provider, db = setup(tmp_path, fake_provider, inline_worker)
    provider.result = StopResult(False, "synthetic_timeout", True)
    for step in (0, 600, 601, 602, 603, 604, 605, 606, 607, 608, 609, 610, 611, 612, 613):
        tick(engine, clock, step)
    assert engine.state.value == "STOP_FAILED" and len(provider.stops) == 3
    tick(engine, clock, 10000)
    assert len(provider.stops) == 3
    tick(engine, clock, 10001, replace(IDLE, current_idle=False))
    assert engine.state.value == "ACTIVE"
    engine.close()
    db.close()


def test_inventory_mismatch_and_failed_preflight_never_warn_or_stop(
    tmp_path, fake_provider, inline_worker
):
    engine, clock, provider, db = setup(tmp_path, fake_provider, inline_worker)
    # Initial result is already captured by the synchronous fake worker.
    engine.worker.result = ("initial", CheckResult(True, "synthetic", 2))
    tick(engine, clock, 0)
    assert engine.state.value == "ACTIVE" and "mismatch" in engine.blocked_reason
    assert not provider.stops
    engine.close()
    db.close()


@pytest.mark.parametrize("count", [True, 1.0])
def test_malformed_helper_count_blocks_warning_and_action(
    tmp_path, fake_provider, inline_worker, count
):
    engine, clock, provider, db = setup(tmp_path, fake_provider, inline_worker)
    engine.config.action.full_machine_gpu_uuids = ["GPU-0"]
    engine.worker.result = ("initial", CheckResult(True, "synthetic", count))
    try:
        for at in (0, 600, 601, 602, 603, 604):
            tick(engine, clock, at)
        assert engine.state.value == "ACTIVE" and not provider.stops
        assert engine.blocked_reason == "invalid_provider_assigned_count"
        assert not db.stop_estimates(0, clock.time() + 1)
    finally:
        engine.close()
        db.close()


@pytest.mark.parametrize("allow,expected", [("abort", "ACTIVE"), ("continue", "STOPPING")])
def test_hook_failure_and_explicit_continue(
    tmp_path, fake_provider, inline_worker, monkeypatch, allow, expected
):
    class Hook:
        def __init__(self, *args):
            pass

        def poll(self, now):
            return CommandResult(False, "timeout", "synthetic stdout", "synthetic stderr")

        def close(self):
            pass

        def cancel(self, now):
            pass

    monkeypatch.setattr("idlestop.enforcement.Command", Hook)
    config = Config(
        enforce=True, action={"pre_stop_hook": "synthetic-command", "on_hook_failure": allow}
    )
    engine, clock, provider, db = setup(tmp_path, fake_provider, inline_worker, config)
    tick(engine, clock, 0)
    tick(engine, clock, 600)
    assert engine.state.value == "PRE_STOP_HOOK"
    tick(engine, clock, 601)
    assert engine.state.value == expected and not provider.stops
    assert "synthetic stdout" in (tmp_path / "events.jsonl").read_text()
    engine.close()
    db.close()


def test_late_acceptance_after_cancel_is_retained_not_recalled(
    tmp_path, fake_provider, inline_worker
):
    engine, clock, provider, db = setup(tmp_path, fake_provider, inline_worker)
    for step in (0, 600, 601, 602, 603):
        tick(engine, clock, step)
    assert provider.stops == [False]
    tick(engine, clock, 604, replace(IDLE, current_idle=False))
    assert engine.state.value == "STOPPED"
    assert "cannot recall" in (tmp_path / "events.jsonl").read_text()
    assert len(db.stop_estimates(0, clock.time() + 1)) == 1
    engine.close()
    db.close()


@pytest.mark.parametrize("cause", ["slow_audit", "new_control"])
def test_audit_boundary_rechecks_freshness_and_new_controls(
    tmp_path, fake_provider, inline_worker, monkeypatch, cause
):
    engine, clock, provider, db = setup(tmp_path, fake_provider, inline_worker)
    for step in (0, 600, 601, 602):
        tick(engine, clock, step)
    record = db.record_message

    def delayed(ts, state, reason):
        record(ts, state, reason)
        if reason.startswith("Dispatching"):
            if cause == "slow_audit":
                clock.sleep(2)
            else:
                db.request("cancel", clock.time())

    monkeypatch.setattr(db, "record_message", delayed)
    tick(engine, clock, 603)
    assert engine.state.value == "ACTIVE" and not provider.stops
    assert not db.stop_estimates(0, clock.time() + 1)
    engine.close()
    db.close()


def test_inventory_change_during_preflight_blocks_dispatch_and_stays_failed(
    tmp_path, fake_provider, inline_worker
):
    engine, clock, provider, db = setup(tmp_path, fake_provider, inline_worker)
    tick(engine, clock, 0)
    tick(engine, clock, 600)
    provider.count = 2
    tick(engine, clock, 601)
    tick(engine, clock, 602)
    assert engine.state.value == "STOP_FAILED" and not provider.stops
    tick(engine, clock, 603)
    assert engine.state.value == "STOP_FAILED" and not provider.stops
    engine.close()
    db.close()


def test_stopping_notification_gets_bounded_chance_without_blocking_controls(
    tmp_path, fake_provider, inline_worker
):
    engine, clock, provider, db = setup(tmp_path, fake_provider, inline_worker)

    class PendingSink:
        def submit(self, *args):
            pass

    class Notifier:
        name = "ntfy"

    engine.dispatcher = PendingSink()
    engine.notifiers = [Notifier()]
    for step in (0, 600, 601, 602, 603, 612):
        tick(engine, clock, step)
    assert not provider.stops and engine.state.value == "STOPPING"
    tick(engine, clock, 613)
    assert provider.stops == [False]  # Outage is nonfatal after the bounded wait.
    tick(engine, clock, 614)
    assert engine.state.value == "STOPPED"
    engine.close()
    db.close()


def test_cancel_while_waiting_for_stopping_notification_prevents_dispatch(
    tmp_path, fake_provider, inline_worker
):
    engine, clock, provider, db = setup(tmp_path, fake_provider, inline_worker)

    class PendingSink:
        def submit(self, *args):
            pass

    class Notifier:
        name = "ntfy"

    engine.dispatcher = PendingSink()
    engine.notifiers = [Notifier()]
    for step in (0, 600, 601, 602, 603):
        tick(engine, clock, step)
    tick(engine, clock, 604, cancelled=True)
    assert not provider.stops and engine.state.value == "ACTIVE"
    engine.close()
    db.close()


def test_warning_audit_latency_cannot_shorten_cancel_window(
    tmp_path, fake_provider, inline_worker, monkeypatch
):
    engine, clock, provider, db = setup(tmp_path, fake_provider, inline_worker)
    record = db.record_transition

    def slow(event, *args, **kwargs):
        result = record(event, *args, **kwargs)
        if event.to_state == "WARNING":
            clock.sleep(30)
        return result

    monkeypatch.setattr(db, "record_transition", slow)
    tick(engine, clock, 0)
    assert engine.policy.deadline == 630
    tick(engine, clock, 629)
    assert engine.state.value == "WARNING" and not provider.stops
    engine.close()
    db.close()
