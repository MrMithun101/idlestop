"""Pure policy transitions. Effects belong to the daemon and narrow adapters."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from idlestop.detector import Detection


class State(str, Enum):
    ACTIVE = "ACTIVE"
    IDLE = "IDLE"
    WARNING = "WARNING"
    PRE_STOP_HOOK = "PRE_STOP_HOOK"
    STOPPING = "STOPPING"
    STOPPED = "STOPPED"
    STOP_FAILED = "STOP_FAILED"


@dataclass(frozen=True)
class Transition:
    ts: float
    from_state: str
    to_state: str
    reason: str
    idle_minutes: float
    avg_util: float
    network_mbps: float | None


class DryRunPolicy:
    def __init__(self, enforce: bool = False) -> None:
        if enforce:
            raise ValueError("Use EnforcePolicy for explicitly enabled enforcement")
        self.state = State.ACTIVE

    def update(self, detection: Detection, ts: float) -> Transition | None:
        target = State.IDLE if detection.qualified and detection.current_idle else State.ACTIVE
        if target == self.state:
            return None
        previous = self.state
        self.state = target
        return Transition(
            ts,
            previous.value,
            target.value,
            detection.reason,
            detection.idle_seconds / 60,
            detection.avg_util,
            detection.net_mbps,
        )


class EnforcePolicy:
    """A pending decision expires on any activity, unknown, pause, or cancel.

    Durations use monotonic time. No provider, subprocess, network, or storage
    access is hidden here. STOPPED means an accepted request, not observed power-off.
    """

    def __init__(self, cancel_window: float) -> None:
        self.state = State.ACTIVE
        self.cancel_window = cancel_window
        self.deadline: float | None = None
        self.retry_at = 0.0
        self.attempts = 0
        self.inflight = False

    def _transition(self, target: State, ts: float, reason: str, d: Detection) -> Transition:
        old = self.state
        self.state = target
        return Transition(
            ts, old.value, target.value, reason, d.idle_seconds / 60, d.avg_util, d.net_mbps
        )

    def observe(
        self, d: Detection, ts: float, now: float, cancelled: bool = False
    ) -> Transition | None:
        if self.state == State.STOPPED:
            return None
        if cancelled or not d.known or not d.current_idle:
            if self.state == State.ACTIVE:
                return None
            self.deadline = None
            self.inflight = False
            reason = (
                "Stop cancelled: control request" if cancelled else f"Stop cancelled: {d.reason}"
            )
            return self._transition(State.ACTIVE, ts, reason, d)
        if self.state == State.ACTIVE and d.qualified:
            self.deadline = now + self.cancel_window
            self.attempts = 0
            self.retry_at = now
            return self._transition(
                State.WARNING, ts, "Idle window met; warning and cancel countdown started", d
            )
        if self.state == State.WARNING and self.deadline is not None and now >= self.deadline:
            return self._transition(
                State.PRE_STOP_HOOK, ts, "Cancel window elapsed; preparing safety hook", d
            )
        return None

    def hook_finished(
        self, success: bool, allow_failure: bool, ts: float, d: Detection
    ) -> Transition:
        if self.state != State.PRE_STOP_HOOK:
            raise ValueError("No pending hook")
        if not success and not allow_failure:
            self.deadline = None
            return self._transition(State.ACTIVE, ts, "Safety hook failed; stop aborted", d)
        return self._transition(
            State.STOPPING,
            ts,
            "Safety hook complete; fresh telemetry and controls required before stop"
            if success
            else "Safety hook failed; explicit on_hook_failure=continue permits proceeding",
            d,
        )

    def begin_attempt(self, now: float) -> bool:
        if self.state != State.STOPPING or self.inflight or now < self.retry_at:
            return False
        self.attempts += 1
        self.inflight = True
        return True

    def stop_finished(
        self,
        success: bool,
        retryable: bool,
        ts: float,
        now: float,
        d: Detection,
        detail: str,
    ) -> Transition:
        if self.state != State.STOPPING or not self.inflight:
            raise ValueError("No pending stop attempt")
        self.inflight = False
        if success:
            self.deadline = None
            return self._transition(
                State.STOPPED, ts, f"Provider request accepted ({detail}); shutdown unconfirmed", d
            )
        if retryable and self.attempts < 3:
            self.retry_at = now + 2.0 ** (self.attempts - 1)
            return self._transition(
                State.STOPPING,
                ts,
                f"Stop attempt {self.attempts} failed ({detail}); recheck before retry",
                d,
            )
        self.deadline = None
        return self._transition(
            State.STOP_FAILED,
            ts,
            f"Stop failed ({detail}); still monitoring; no automatic retry for this idle episode",
            d,
        )
