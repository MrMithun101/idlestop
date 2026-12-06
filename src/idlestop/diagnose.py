"""Bounded, explainable diagnosis. Findings never participate in enforcement."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Literal, Optional, Union

from pydantic import Field

from idlestop.config import Config, StrictModel
from idlestop.cost import PriceQuote
from idlestop.gpu.base import SampleBatch

# Suggestions are hypotheses, not profiler results. Official guidance checked 2026-12-06:
# https://docs.pytorch.org/tutorials/recipes/recipes/tuning_guide.html
# https://docs.pytorch.org/docs/2.15/data.html#torch.utils.data.DataLoader
# num_workers/pin_memory/prefetch_factor are tuning options; no torch dependency
# or automatic workload changes are introduced. Sampling can alias short bursts.

Program = Literal["python", "jupyter", "training launcher"]
Kind = Literal["memory_holding", "data_loading", "short_bursts", "partial_gpu"]
# Pydantic evaluates field types on Python 3.9; a runtime alias avoids adding
# an annotation-backport dependency solely for PEP 604 union syntax.
RuleValue = Union[float, int, bool]


class ProcessEvidence(StrictModel):
    pid: int = Field(gt=0)
    start_time_ticks: Optional[int] = Field(None, ge=0)
    program: Optional[Program] = None
    present_seconds: float = Field(0, ge=0)
    holding_idle_seconds: float = Field(0, ge=0)
    cpu_known_seconds: float = Field(0, ge=0)
    cpu_high_seconds: float = Field(0, ge=0)
    cpu_percent_seconds: float = Field(0, ge=0)
    max_memory_mb: int = Field(0, ge=0)


class GpuEvidence(StrictModel):
    uuid: str
    index: int = Field(ge=0)
    observed_seconds: float = Field(0, ge=0)
    idle_seconds: float = Field(0, ge=0)
    partial_idle_seconds: float = Field(0, ge=0)
    util_percent_seconds: float = Field(0, ge=0)
    short_cycles: int = Field(0, ge=0)
    processes: list[ProcessEvidence] = Field(default_factory=list, max_length=128)
    processes_truncated: bool = False


class Finding(StrictModel):
    kind: Kind
    gpu_uuid: str
    gpu_index: int = Field(ge=0)
    process: Optional[ProcessEvidence] = None


class DiagnosisWindow(StrictModel):
    schema_version: Literal[1] = 1
    start: float = Field(ge=0)
    end: float = Field(ge=0)
    gpu_count: int = Field(gt=0, le=64)
    assigned_inventory_verified: bool = False
    gpus: list[GpuEvidence] = Field(max_length=64)
    findings: list[Finding] = Field(default_factory=list)
    rules: dict[str, RuleValue]
    # Quote stays in separate Storage columns; this model contains no arbitrary
    # process names, command arguments, users or provider/auth exception strings.


def evaluate(gpu: GpuEvidence, duration: float, config: Config) -> list[Finding]:
    """Pure rules over one complete window; time-weighted observations, no imputation."""
    rules = config.diagnosis
    observed = gpu.observed_seconds
    if duration < rules.window - 1e-6 or observed < duration * rules.min_coverage or not observed:
        return []
    findings = []

    def found(kind: Kind, process: ProcessEvidence | None = None) -> Finding:
        return Finding(kind=kind, gpu_uuid=gpu.uuid, gpu_index=gpu.index, process=process)

    if not gpu.processes_truncated:
        for process in gpu.processes:
            if (
                gpu.idle_seconds >= observed * rules.holding_idle_fraction
                and process.holding_idle_seconds >= observed * rules.holding_idle_fraction
                and process.max_memory_mb >= rules.holding_memory_mb
            ):
                findings.append(found("memory_holding", process))
    repeated = gpu.short_cycles >= rules.min_cycles
    low = gpu.util_percent_seconds / observed <= rules.low_util_threshold
    loading = (
        []
        if gpu.processes_truncated
        else [
            p
            for p in gpu.processes
            if p.start_time_ticks is not None
            and p.cpu_high_seconds >= duration * rules.cpu_high_fraction
        ]
    )
    if repeated and low and loading:
        findings.append(found("data_loading", max(loading, key=lambda p: p.cpu_high_seconds)))
    elif repeated:
        findings.append(found("short_bursts"))
    if (
        gpu.idle_seconds >= observed * rules.partial_idle_fraction
        and gpu.partial_idle_seconds >= observed * rules.peer_busy_fraction
    ):
        findings.append(found("partial_gpu"))
    return findings


@dataclass
class _GpuAccumulator:
    evidence: GpuEvidence
    owners: dict[tuple[int, int | None], ProcessEvidence] = field(default_factory=dict)
    previous_idle: bool | None = None
    busy_seconds: float = 0
    busy_bracketed: bool = False

    def break_cycle(self) -> None:
        self.previous_idle = None
        self.busy_seconds = 0
        self.busy_bracketed = False


class Diagnoser:
    """Streaming nonoverlapping windows; bounded by inventory/owners, not run duration."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self.start_tick: float | None = None
        self.start_wall = 0.0
        self.previous: tuple[float, SampleBatch] | None = None
        self.gpus: dict[str, _GpuAccumulator] = {}
        self.quote: PriceQuote | None = None
        self.completed_quote: PriceQuote | None = None
        self.inventory_verified = False

    def _reset(
        self, batch: SampleBatch, tick: float, quote: PriceQuote, inventory_verified: bool
    ) -> None:
        self.start_tick, self.start_wall = tick, batch.ts
        self.previous = None
        self.gpus = {
            g.uuid: _GpuAccumulator(GpuEvidence(uuid=g.uuid, index=g.index))
            for g in batch.gpus[:64]
            if g.index >= 0
        }
        self.quote = quote
        self.inventory_verified = inventory_verified

    @staticmethod
    def _valid(batch: SampleBatch) -> bool:
        return (
            0 < len(batch.gpus) <= 64
            and not batch.errors
            and batch.inventory_complete
            and {g.uuid for g in batch.gpus} == batch.expected_uuids
            and len({g.uuid for g in batch.gpus}) == len(batch.gpus)
            and all(
                g.index >= 0
                and 0 <= g.util_gpu <= 100
                and 0 <= g.util_mem <= 100
                and g.mem_total_mb > 0
                and 0 <= g.mem_used_mb <= g.mem_total_mb
                for g in batch.gpus
            )
        )

    def update(
        self,
        batch: SampleBatch,
        tick: float,
        quote: PriceQuote,
        *,
        inventory_verified: bool = False,
    ) -> DiagnosisWindow | None:
        if not self.config.diagnosis.enabled:
            return None
        if not math.isfinite(tick) or not math.isfinite(batch.ts) or batch.ts < 0:
            self.previous = None
            self.start_tick = None
            self.gpus.clear()
            return None
        if not self.gpus or self.start_tick is None:
            self._reset(batch, tick, quote, inventory_verified)
        assert self.start_tick is not None
        previous = self.previous
        if (
            {g.uuid: g.index for g in batch.gpus}
            != {uuid: a.evidence.index for uuid, a in self.gpus.items()}
            or self.quote != quote
            or self.inventory_verified != inventory_verified
            or (
                previous
                and (tick <= previous[0] or abs(batch.ts - previous[1].ts - tick + previous[0]) > 5)
            )
        ):
            self._reset(batch, tick, quote, inventory_verified)
            previous = None
        result = None
        boundary = self.start_tick + self.config.diagnosis.window
        contiguous = bool(
            previous is not None
            and 0 < tick - previous[0] <= self.config.detection.sample_interval * 1.5
            and self._valid(previous[1])
            and self._valid(batch)
        )
        if contiguous and previous is not None:
            self._consume(batch, min(tick, boundary) - previous[0])
        else:
            for gpu in self.gpus.values():
                gpu.break_cycle()
        if tick >= boundary:
            result = self._finish()
            self.completed_quote = self.quote
            # A long gap skips empty windows in constant time. Never claim its
            # duration as observations, and never carry a burst across a window.
            new_tick = boundary if contiguous else tick
            new_wall = batch.ts - (tick - new_tick)
            self._reset(batch, new_tick, quote, inventory_verified)
            self.start_wall = new_wall
            if contiguous and tick > boundary:
                self._consume(batch, tick - boundary)
        self.previous = (tick, batch)
        return result

    def _consume(self, batch: SampleBatch, seconds: float) -> None:
        if seconds <= 0:
            return
        detection = self.config.detection
        rules = self.config.diagnosis
        idle = {
            g.uuid: g.util_gpu <= detection.gpu_util_threshold
            and g.util_mem <= detection.mem_util_threshold
            for g in batch.gpus
        }
        for gpu in batch.gpus:
            accumulator = self.gpus[gpu.uuid]
            evidence = accumulator.evidence
            is_idle = idle[gpu.uuid]
            evidence.observed_seconds += seconds
            evidence.util_percent_seconds += gpu.util_gpu * seconds
            if is_idle:
                evidence.idle_seconds += seconds
                if any(not flag for uuid, flag in idle.items() if uuid != gpu.uuid):
                    evidence.partial_idle_seconds += seconds
                if accumulator.previous_idle is False:
                    if (
                        accumulator.busy_bracketed
                        and accumulator.busy_seconds <= rules.max_busy_burst
                    ):
                        evidence.short_cycles += 1
                    accumulator.busy_seconds = 0
            else:
                if accumulator.previous_idle is not False:
                    accumulator.busy_bracketed = accumulator.previous_idle is True
                    accumulator.busy_seconds = 0
                accumulator.busy_seconds += seconds
            accumulator.previous_idle = is_idle
            seen: set[tuple[int, int | None]] = set()
            for process in gpu.processes:
                key = (process.pid, process.start_time_ticks)
                if (
                    process.pid <= 0
                    or key in seen
                    or (process.start_time_ticks is not None and process.start_time_ticks < 0)
                ):
                    continue
                seen.add(key)
                if key not in accumulator.owners:
                    if len(accumulator.owners) >= 128:
                        evidence.processes_truncated = True
                        continue
                    program = (
                        process.program
                        if process.program in {"python", "jupyter", "training launcher"}
                        else None
                    )
                    item = ProcessEvidence(
                        pid=process.pid, start_time_ticks=process.start_time_ticks, program=program
                    )
                    accumulator.owners[key] = item
                    evidence.processes.append(item)
                item = accumulator.owners[key]
                item.present_seconds += seconds
                memory = process.mem_used_mb
                if memory is not None and 0 <= memory <= gpu.mem_total_mb:
                    item.max_memory_mb = max(item.max_memory_mb, memory)
                    if is_idle and memory >= rules.holding_memory_mb:
                        item.holding_idle_seconds += seconds
                cpu = process.cpu_percent
                if (
                    cpu is not None
                    and math.isfinite(cpu)
                    and cpu >= 0
                    and process.start_time_ticks is not None
                ):
                    item.cpu_known_seconds += seconds
                    item.cpu_percent_seconds += cpu * seconds
                    if cpu >= rules.cpu_threshold:
                        item.cpu_high_seconds += seconds

    def _finish(self) -> DiagnosisWindow:
        duration = self.config.diagnosis.window
        gpus = [a.evidence for a in self.gpus.values()]
        return DiagnosisWindow(
            start=self.start_wall,
            end=self.start_wall + duration,
            gpu_count=max(1, len(gpus)),
            assigned_inventory_verified=self.inventory_verified,
            gpus=gpus,
            findings=[f for g in gpus for f in evaluate(g, duration, self.config)],
            rules=self.config.diagnosis.model_dump(),
        )
