"""Phase 1 has only ACTIVE and IDLE. There are no stop-capable effects."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from idlestop.detector import Detection


class State(str, Enum):
    ACTIVE = "ACTIVE"
    IDLE = "IDLE"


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
            raise ValueError("Enforcement is unavailable in Phase 1; use dry run")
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
