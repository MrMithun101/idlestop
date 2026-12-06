from dataclasses import replace

import pytest

from idlestop.detector import Detection
from idlestop.policy import EnforcePolicy, State

IDLE = Detection(True, True, True, "idle", 1800, 1, 0, 0)


def warning():
    policy = EnforcePolicy(600)
    event = policy.observe(IDLE, 1000, 10)
    assert event.to_state == "WARNING" and policy.deadline == 610
    return policy


def stopping():
    policy = warning()
    assert policy.observe(IDLE, 1600, 610).to_state == "PRE_STOP_HOOK"
    assert policy.hook_finished(True, False, 1600, IDLE).to_state == "STOPPING"
    return policy


def test_warning_deadline_is_monotonic_not_wall_time():
    policy = EnforcePolicy(600)
    assert policy.observe(replace(IDLE, qualified=False), 0, 0) is None
    policy.observe(IDLE, 0, 0)
    assert policy.observe(IDLE, 999999, 599) is None
    assert policy.observe(IDLE, -9999, 600).to_state == "PRE_STOP_HOOK"


@pytest.mark.parametrize(
    "state", [State.WARNING, State.PRE_STOP_HOOK, State.STOPPING, State.STOP_FAILED]
)
@pytest.mark.parametrize("cause", ["active", "unknown", "control"])
def test_every_pending_state_cancels_on_activity_unknown_or_controls(state, cause):
    policy = warning()
    policy.state = state
    detection = replace(IDLE, current_idle=False) if cause == "active" else IDLE
    if cause == "unknown":
        detection = replace(IDLE, known=False)
    event = policy.observe(detection, 1010, 20, cancelled=cause == "control")
    assert event.to_state == "ACTIVE"
    assert policy.deadline is None and not policy.inflight


def test_hook_failure_aborts_unless_explicitly_configured():
    policy = warning()
    policy.observe(IDLE, 1600, 610)
    assert policy.hook_finished(False, False, 1601, IDLE).to_state == "ACTIVE"
    assert policy.observe(replace(IDLE, qualified=False), 1602, 612) is None
    policy = warning()
    policy.observe(IDLE, 1600, 610)
    assert policy.hook_finished(False, True, 1601, IDLE).to_state == "STOPPING"


def test_retry_backoff_three_total_attempts_then_wait_for_activity():
    policy = stopping()
    assert policy.begin_attempt(610)
    assert not policy.begin_attempt(610)
    assert policy.stop_finished(False, True, 1600, 610, IDLE, "timeout").to_state == "STOPPING"
    assert not policy.begin_attempt(610.99)
    assert policy.begin_attempt(611)
    policy.stop_finished(False, True, 1601, 611, IDLE, "timeout")
    assert not policy.begin_attempt(612.99)
    assert policy.begin_attempt(613)
    assert policy.stop_finished(False, True, 1603, 613, IDLE, "timeout").to_state == "STOP_FAILED"
    assert not policy.begin_attempt(9999)
    assert policy.observe(IDLE, 9999, 9999) is None
    assert policy.attempts == 3


def test_acceptance_is_terminal_and_permanent_errors_do_not_retry():
    policy = stopping()
    policy.begin_attempt(610)
    event = policy.stop_finished(True, False, 1600, 610, IDLE, "accepted")
    assert event.to_state == "STOPPED" and "unconfirmed" in event.reason
    assert policy.observe(IDLE, 1601, 611, cancelled=True) is None
    policy = stopping()
    policy.begin_attempt(610)
    assert (
        policy.stop_finished(False, False, 1600, 610, IDLE, "forbidden").to_state == "STOP_FAILED"
    )
    with pytest.raises(ValueError, match="No pending"):
        policy.stop_finished(False, False, 1601, 611, IDLE, "forbidden")
    with pytest.raises(ValueError, match="No pending hook"):
        policy.hook_finished(True, False, 1601, IDLE)
