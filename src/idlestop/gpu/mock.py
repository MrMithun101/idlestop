"""Deterministic YAML replay. Mock samples can never reach real provider code."""

from __future__ import annotations

import hashlib
import random
from pathlib import Path
from typing import Literal, Optional

import yaml
from pydantic import Field, model_validator

from idlestop.clock import Clock
from idlestop.config import Duration, StrictModel
from idlestop.gpu.base import GpuProcess, GpuReading, GpuSample, HostSample, SampleBatch
from idlestop.host import program_category

SCENARIOS = Path(__file__).resolve().parent.parent / "data" / "scenarios"


class Signal(StrictModel):
    mean: float = Field(0, ge=0, le=100)
    jitter: float = Field(0, ge=0, le=100)


class Process(StrictModel):
    pid: int = Field(1, gt=0)
    name: Optional[str] = None
    user: Optional[str] = None
    mem_used_mb: Optional[int] = Field(None, ge=0)
    cpu_percent: Optional[float] = Field(None, ge=0)
    start_time_ticks: int = Field(1, ge=0)
    uid: Optional[int] = Field(None, ge=0, le=4294967294, strict=True)


class GpuValues(StrictModel):
    util_gpu: Signal = Field(default_factory=Signal)
    util_mem: Signal = Field(default_factory=Signal)
    mem_used_mb: int = Field(0, ge=0)
    processes: list[Process] = Field(default_factory=list)


class Segment(GpuValues):
    duration: Duration
    repeat: int = Field(1, ge=1, le=10000)
    net_rx_mbps: float = Field(0.01, ge=0)
    net_tx_mbps: float = Field(0, ge=0)
    cpu_percent: float = Field(0, ge=0, le=100)
    gpu_overrides: dict[int, GpuValues] = Field(default_factory=dict)


class ControlEvent(StrictModel):
    at: float = Field(0, ge=0)
    command: Literal["pause", "resume", "cancel"]
    duration: Duration = 7200.0


class Expectation(StrictModel):
    idle: bool
    first_idle_seconds: Optional[list[float]] = None
    stop_after_minutes_from_idle_start: Optional[list[float]] = None


class Scenario(StrictModel):
    name: str
    description: str
    gpus: int = Field(1, ge=1, le=64)
    gpu_name: str = "NVIDIA A100-SXM4-80GB"
    mem_total_mb: int = Field(81920, gt=0)
    seed: int = 7
    repeat: int = Field(1, ge=1, le=10000)
    segments: list[Segment] = Field(min_length=1)
    keepalive_processes: list[str] = Field(default_factory=list)
    events: list[ControlEvent] = Field(default_factory=list)
    expect: Expectation

    @model_validator(mode="after")
    def gpu_bounds(self) -> Scenario:
        for segment in self.segments:
            values = [segment, *segment.gpu_overrides.values()]
            if any(v.mem_used_mb > self.mem_total_mb for v in values):
                raise ValueError("segment memory exceeds GPU capacity")
            if any(i < 0 or i >= self.gpus for i in segment.gpu_overrides):
                raise ValueError("GPU override index is outside the scenario inventory")
        return self

    @property
    def duration(self) -> float:
        return sum(s.duration * s.repeat for s in self.segments) * self.repeat


def load_scenario(name: str) -> Scenario:
    # Names only: demos cannot traverse into arbitrary YAML or a credentials file.
    if name not in {p.stem for p in SCENARIOS.glob("*.yaml")}:
        raise ValueError(f"Unknown scenario {name!r}; choose from {', '.join(scenario_names())}")
    return Scenario.model_validate(yaml.safe_load((SCENARIOS / f"{name}.yaml").read_text()))


def scenario_names() -> list[str]:
    return sorted(p.stem for p in SCENARIOS.glob("*.yaml"))


class MockBackend:
    def __init__(self, scenario: Scenario, clock: Clock) -> None:
        self.scenario = scenario
        self.clock = clock
        self.start = clock.monotonic()
        self.expected = frozenset(f"GPU-MOCK-{i}" for i in range(scenario.gpus))

    def _segment(self) -> Segment:
        elapsed = max(0.0, self.clock.monotonic() - self.start)
        cycle = self.scenario.duration / self.scenario.repeat
        if elapsed >= self.scenario.duration:
            return self.scenario.segments[-1]
        elapsed %= cycle
        for segment in self.scenario.segments:
            if elapsed < segment.duration * segment.repeat:
                return segment
            elapsed -= segment.duration * segment.repeat
        return self.scenario.segments[-1]

    def sample(self, ts: float) -> GpuReading:
        segment = self._segment()
        samples = []
        for index in range(self.scenario.gpus):
            values = segment.gpu_overrides.get(index, segment)
            # Stable by timestamp, GPU, and seed; not dependent on call order.
            key = f"{self.scenario.seed}:{ts:.6f}:{index}".encode()
            rng = random.Random(int.from_bytes(hashlib.sha256(key).digest()[:8], "big"))
            gpu = round(
                max(
                    0,
                    min(
                        100,
                        values.util_gpu.mean
                        + rng.uniform(-values.util_gpu.jitter, values.util_gpu.jitter),
                    ),
                )
            )
            mem = round(
                max(
                    0,
                    min(
                        100,
                        values.util_mem.mean
                        + rng.uniform(-values.util_mem.jitter, values.util_mem.jitter),
                    ),
                )
            )
            samples.append(
                GpuSample(
                    ts,
                    index,
                    f"GPU-MOCK-{index}",
                    self.scenario.gpu_name,
                    gpu,
                    mem,
                    values.mem_used_mb,
                    self.scenario.mem_total_mb,
                    None,
                    [
                        GpuProcess(
                            p.pid,
                            p.name,
                            p.user,
                            p.mem_used_mb,
                            p.cpu_percent,
                            p.start_time_ticks
                            if p.cpu_percent is not None or p.uid is not None
                            else None,
                            program_category(p.name),
                            p.uid,
                        )
                        for p in values.processes
                    ],
                )
            )
        return GpuReading(samples, self.expected)

    def batch(self) -> SampleBatch:
        ts = self.clock.time()
        segment = self._segment()
        reading = self.sample(ts)
        commands = [p.name for gpu in reading.samples for p in gpu.processes if p.name]
        host = HostSample(
            ts,
            segment.net_rx_mbps * 1_000_000,
            segment.net_tx_mbps * 1_000_000,
            segment.cpu_percent,
            commands,
        )
        return SampleBatch(ts, reading.samples, host, self.expected, inventory_complete=True)

    def close(self) -> None:
        pass
