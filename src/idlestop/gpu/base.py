"""Shared samples. Memory uses MiB despite historical `_mb` field names."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class GpuProcess:
    pid: int
    name: str | None
    user: str | None
    mem_used_mb: int | None
    # Optional diagnosis evidence, never an enforcement signal. Percent of ONE core.
    cpu_percent: float | None = None
    start_time_ticks: int | None = None
    program: str | None = None
    uid: int | None = None  # Opt-in, verified effective UID; never a Prometheus label.


@dataclass(frozen=True)
class GpuSample:
    ts: float
    index: int
    uuid: str
    name: str
    util_gpu: int
    util_mem: int
    mem_used_mb: int
    mem_total_mb: int
    power_w: float | None
    processes: list[GpuProcess]
    processes_complete: bool = True  # Owner enumeration, independently of PID/name visibility.


@dataclass(frozen=True)
class HostSample:
    ts: float
    net_rx_bytes_per_s: float
    net_tx_bytes_per_s: float
    cpu_percent: float
    process_cmdlines: list[str]


@dataclass(frozen=True)
class GpuReading:
    samples: list[GpuSample]
    expected_uuids: frozenset[str]
    errors: tuple[str, ...] = ()
    process_visibility: bool = True


def valid_gpu_telemetry(samples: list[GpuSample], expected_uuids: frozenset[str]) -> bool:
    """Require a complete, unique inventory and finite load/memory evidence."""
    uuids = [gpu.uuid for gpu in samples]
    return (
        bool(samples)
        and bool(expected_uuids)
        and len(set(uuids)) == len(uuids)
        and set(uuids) == expected_uuids
        and all(
            all(
                type(value) in (int, float) and math.isfinite(value)
                for value in (gpu.util_gpu, gpu.util_mem, gpu.mem_used_mb, gpu.mem_total_mb)
            )
            and 0 <= gpu.util_gpu <= 100
            and 0 <= gpu.util_mem <= 100
            and gpu.mem_total_mb > 0
            and 0 <= gpu.mem_used_mb <= gpu.mem_total_mb
            for gpu in samples
        )
    )


@dataclass(frozen=True)
class SampleBatch:
    ts: float
    gpus: list[GpuSample]
    host: HostSample | None
    expected_uuids: frozenset[str]
    errors: tuple[str, ...] = ()
    process_visibility: bool = True
    host_valid: bool = True
    # A container can expose only part of its physical host: never infer full visibility.
    inventory_complete: bool = False
    metadata: dict[str, str] = field(default_factory=dict)


class GpuBackend(Protocol):
    def sample(self, ts: float) -> GpuReading: ...
    def close(self) -> None: ...


class BackendUnavailable(RuntimeError):
    """Initialization failed; eligible for the nvidia-smi fallback."""
