"""Explainable rolling-window detection; unknown always blocks eligibility."""

from __future__ import annotations

import math
import re
from collections import deque
from dataclasses import dataclass

from idlestop.config import DetectionConfig
from idlestop.gpu.base import SampleBatch


@dataclass(frozen=True)
class Detection:
    current_idle: bool
    qualified: bool
    known: bool
    reason: str
    idle_seconds: float
    idle_fraction: float
    avg_util: float
    net_mbps: float | None


class Detector:
    def __init__(self, config: DetectionConfig, started_at: float) -> None:
        self.config = config
        self.started_at = started_at
        self.history: deque[tuple[float, bool]] = deque()
        self.network: deque[tuple[float, float, float]] = deque()
        self.history_start: float | None = None
        self.active_start: float | None = None
        self.previous: float | None = None
        self.previous_net: float | None = None
        self.was_qualified = False
        self.patterns = [re.compile(p) for p in config.keepalive_processes]

    def reset(self) -> None:
        """Discard actionable history, preserving a valid network averaging window."""
        self.history.clear()
        self.history_start = None
        self.active_start = None
        self.was_qualified = False

    def _network_rate(self, batch: SampleBatch, now: float, contiguous: bool) -> float | None:
        host = batch.host
        valid = host is not None and batch.host_valid
        if valid and host is not None:
            rate = host.net_rx_bytes_per_s + host.net_tx_bytes_per_s
            valid = math.isfinite(rate) and rate >= 0
        else:
            rate = 0.0
        if not valid or not contiguous:
            self.network.clear()
            self.previous_net = now if valid else None
            return None
        if self.previous_net is not None and now > self.previous_net:
            self.network.append((self.previous_net, now, rate))
        self.previous_net = now
        cutoff = now - 60.0
        while self.network and self.network[0][1] <= cutoff:
            self.network.popleft()
        if not self.network or self.network[0][0] > cutoff + 1e-6:
            return None
        total = sum((end - max(start, cutoff)) * value for start, end, value in self.network)
        return total / 60.0 / 1_000_000

    def update(self, batch: SampleBatch, now: float, paused: bool = False) -> Detection:
        delta = None if self.previous is None else now - self.previous
        contiguous = delta is None or 0 < delta <= self.config.sample_interval * 1.5
        self.previous = now
        net = self._network_rate(batch, now, contiguous)
        avg = sum(g.util_gpu for g in batch.gpus) / len(batch.gpus) if batch.gpus else 0.0
        known = bool(batch.gpus) and not batch.errors and batch.host_valid
        uuids = [g.uuid for g in batch.gpus]
        known = known and bool(batch.expected_uuids)
        known = known and len(set(uuids)) == len(uuids)
        known = known and set(uuids) == batch.expected_uuids and batch.inventory_complete
        known = known and all(
            0 <= g.util_gpu <= 100
            and 0 <= g.util_mem <= 100
            and g.mem_total_mb > 0
            and 0 <= g.mem_used_mb <= g.mem_total_mb
            for g in batch.gpus
        )
        known = known and (not self.patterns or batch.process_visibility)
        known = known and net is not None and contiguous
        reason = "GPU utilization is above the idle thresholds"
        idle = all(
            g.util_gpu <= self.config.gpu_util_threshold
            and g.util_mem <= self.config.mem_util_threshold
            for g in batch.gpus
        )
        suppressed = True
        if not known:
            reason = "Unknown telemetry, incomplete inventory, or network window warming up"
        elif paused:
            reason = "Paused; idle qualification is suppressed"
        elif now - self.started_at < self.config.startup_grace:
            reason = "Startup grace; idle qualification is suppressed"
        elif net is not None and net >= self.config.network_keepalive_mbps:
            reason = "Network keep-alive is active"
        elif batch.host is not None and any(
            pattern.search(command)
            for pattern in self.patterns
            for command in batch.host.process_cmdlines
        ):
            reason = "Configured process keep-alive is active"
        else:
            suppressed = False
        if suppressed:
            self.reset()
            return Detection(False, False, known, reason, 0, 0, avg, net)
        if self.was_qualified and not idle:
            self.reset()
        if idle:
            self.active_start = None
            reason = "All observed GPUs are below both idle thresholds"
        else:
            if self.active_start is None:
                self.active_start = now
            if now - self.active_start > self.config.max_active_burst:
                self.history.clear()
                self.history_start = None
        if self.history_start is None:
            self.history_start = now
        self.history.append((now, idle))
        cutoff = now - self.config.idle_window
        while self.history and self.history[0][0] <= cutoff:
            self.history.popleft()
        fraction = sum(item[1] for item in self.history) / len(self.history)
        elapsed = now - self.history_start
        qualified = idle and elapsed >= self.config.idle_window
        qualified = qualified and fraction >= self.config.idle_fraction
        self.was_qualified = qualified
        if qualified:
            reason = "Idle window met; dry run would begin the warning/cancel flow"
        return Detection(idle, qualified, True, reason, elapsed if idle else 0, fraction, avg, net)
