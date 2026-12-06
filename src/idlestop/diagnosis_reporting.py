"""Read-only aggregation of completed diagnosis windows and separate allocations."""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import Decimal

from idlestop.cost import ZERO, amount, dollars, overlap, usd
from idlestop.diagnose import DiagnosisWindow, Finding


@dataclass
class _Summary:
    finding: Finding
    session: str
    first: float
    last: float
    windows: int = 0
    window_seconds: float = 0
    observed: float = 0
    idle: float = 0
    partial: float = 0
    util: float = 0
    cycles: float = 0
    cpu_known: float = 0
    cpu_high: float = 0
    cpu_total: float = 0
    max_memory: int = 0
    allocated: Decimal = ZERO
    unpriced_partial: float = 0
    unverified_partial: float = 0
    clipped: bool = False
    quotes: dict[str, dict[str, object]] = field(default_factory=dict)
    rules: dict[str, dict[str, float | int | bool]] = field(default_factory=dict)
    allocations: dict[str, dict[str, object]] = field(default_factory=dict)

    def render(self, what_if: bool) -> dict[str, object]:
        f = self.finding
        owner = f.process
        process = (
            None
            if owner is None
            else {
                "pid": owner.pid,
                "start_time_ticks": owner.start_time_ticks,
                "program": owner.program,
                "monitor_session": self.session,
            }
        )
        owner_label = (
            "" if owner is None else (f"PID {owner.pid}, {owner.program or 'program unavailable'}")
        )
        idle_percent = 100 * self.idle / self.observed if self.observed else 0
        mean_gpu = self.util / self.observed if self.observed else 0
        mean_cpu = self.cpu_total / self.cpu_known if self.cpu_known else None
        allocated = (
            None if self.unpriced_partial or self.unverified_partial else usd(self.allocated)
        )
        prefix = f"GPU {f.gpu_index}: "
        if f.kind == "memory_holding":
            message = prefix + (
                f"process holding memory while idle ({owner_label}; up to {self.max_memory} MiB). "
                "Possible forgotten process or notebook kernel still running."
            )
            fix = (
                "Check the workload, save work, then close unused notebook kernels "
                "or end the forgotten process yourself."
            )
        elif f.kind == "data_loading":
            message = prefix + (
                f"likely data-loading bottleneck ({owner_label}; mean GPU {mean_gpu:.1f}%, "
                f"owner CPU {mean_cpu or 0:.1f}% of one core)."
            )
            # Verified tuning options, not guaranteed fixes:
            # https://docs.pytorch.org/tutorials/recipes/recipes/tuning_guide.html
            # https://docs.pytorch.org/docs/2.15/data.html#torch.utils.data.DataLoader
            fix = (
                "Profile the input pipeline; try more DataLoader num_workers, pin_memory=True, "
                "and prefetching (prefetch_factor with num_workers > 0). "
                "Check host RAM and benchmark."
            )
        elif f.kind == "short_bursts":
            message = (
                prefix
                + "frequent sync points or small batches may explain repeated short GPU bursts."
            )
            fix = (
                "Profile synchronization and transfers; try a larger batch size "
                "if GPU memory allows. "
                "The sampled pattern alone does not prove the cause."
            )
        else:
            cost = (
                "Allocation unavailable: assigned GPU inventory unverified"
                if self.unverified_partial
                else "Unpriced allocation"
                if allocated is None
                else f"${allocated} estimated allocation"
            )
            message = (
                f"{cost} | GPU {f.gpu_index} idle {idle_percent:.1f}% of observed time; "
                "some of that time had a busy peer."
            )
            fix = "Consider a smaller instance after checking workload capacity and throughput."
        return {
            "kind": f.kind,
            "gpu_uuid": f.gpu_uuid,
            "gpu_index": f.gpu_index,
            "process": process,
            "finding": message,
            "suggested_fix": fix,
            "first_window_start": self.first,
            "last_window_end": self.last,
            "matched_windows": self.windows,
            "evidence": {
                "window_seconds_in_range": self.window_seconds,
                "observed_seconds": self.observed,
                "coverage_fraction": self.observed / self.window_seconds
                if self.window_seconds
                else 0,
                "idle_seconds": self.idle,
                "idle_fraction": self.idle / self.observed if self.observed else 0,
                "idle_with_busy_peer_seconds": self.partial,
                "mean_gpu_utilization_percent": mean_gpu,
                "short_cycles_estimate": self.cycles,
                "process_cpu_known_seconds": self.cpu_known,
                "process_cpu_high_seconds": self.cpu_high,
                "mean_process_cpu_percent_one_core": mean_cpu,
                "max_process_memory_mb": self.max_memory,
                "range_clipping_approximate": self.clipped,
            },
            "estimated_allocated_idle_dollars": allocated if f.kind == "partial_gpu" else None,
            "priced_allocation_subtotal_dollars": usd(self.allocated)
            if f.kind == "partial_gpu"
            else None,
            "unpriced_partial_idle_seconds": self.unpriced_partial,
            "unverified_inventory_partial_idle_seconds": self.unverified_partial,
            "allocation_snapshots": list(self.allocations.values()),
            "allocation_basis": (
                "recorded whole-machine rate / recorded GPU count; idle alongside busy peer"
            )
            if f.kind == "partial_gpu"
            else None,
            "is_what_if": what_if,
            "historical_price_quotes": list(self.quotes.values()),
            "rule_snapshots": list(self.rules.values()),
        }


def summarize_diagnoses(
    records: Iterable[tuple[str, DiagnosisWindow, dict[str, object]]],
    since: float,
    until: float,
    override: Decimal | None = None,
) -> dict[str, object]:
    groups: dict[tuple[str, str, int, str, int, int], _Summary] = {}
    count = 0
    for session, window, quote in records:
        duration = window.end - window.start
        selected = overlap(window.start, window.end, since, until)
        if duration <= 0 or selected <= 0:
            continue
        count += 1
        fraction = selected / duration
        rate = override
        if rate is None and quote.get("hourly_usd") is not None:
            rate = amount(quote["hourly_usd"])
        per_gpu_rate = None if rate is None else rate / window.gpu_count
        gpus = {g.uuid: g for g in window.gpus}
        for f in window.findings:
            gpu = gpus[f.gpu_uuid]
            owner = f.process
            key = (
                f.kind,
                f.gpu_uuid,
                f.gpu_index,
                session if owner else "",
                owner.pid if owner else -1,
                owner.start_time_ticks if owner and owner.start_time_ticks is not None else -1,
            )
            if key not in groups:
                groups[key] = _Summary(f, session, window.start, window.end)
            summary = groups[key]
            summary.first = min(summary.first, window.start)
            summary.last = max(summary.last, window.end)
            summary.windows += 1
            summary.window_seconds += selected
            summary.observed += gpu.observed_seconds * fraction
            summary.idle += gpu.idle_seconds * fraction
            summary.partial += gpu.partial_idle_seconds * fraction
            summary.util += gpu.util_percent_seconds * fraction
            summary.cycles += gpu.short_cycles * fraction
            summary.clipped |= selected < duration
            summary.quotes[json.dumps(quote, sort_keys=True)] = quote
            summary.rules[json.dumps(window.rules, sort_keys=True)] = window.rules
            if owner is not None:
                summary.cpu_known += owner.cpu_known_seconds * fraction
                summary.cpu_high += owner.cpu_high_seconds * fraction
                summary.cpu_total += owner.cpu_percent_seconds * fraction
                summary.max_memory = max(summary.max_memory, owner.max_memory_mb)
            if f.kind == "partial_gpu":
                seconds = gpu.partial_idle_seconds * fraction
                allocation: dict[str, object] = {
                    "gpu_count": window.gpu_count,
                    "assigned_inventory_verified": window.assigned_inventory_verified,
                    "applied_whole_machine_hourly_usd": None if rate is None else str(rate),
                    "historical_price_quote": quote,
                }
                summary.allocations[json.dumps(allocation, sort_keys=True)] = allocation
                allocated = dollars(seconds, per_gpu_rate)
                if not window.assigned_inventory_verified:
                    summary.unverified_partial += seconds
                elif allocated is None:
                    summary.unpriced_partial += seconds
                else:
                    summary.allocated += allocated
    return {
        "diagnosis_schema_version": 1,
        "diagnosis_window_count": count,
        "findings": [g.render(override is not None) for _, g in sorted(groups.items())],
        "diagnosis_notes": [
            "Findings are hypotheses from completed windows, "
            "not profiler results or enforcement signals.",
            "No findings is not proof of a healthy workload; "
            "old data, missing owner CPU and short runs may lack evidence.",
            "Report-boundary windows prorate aggregate statistics; "
            "clipped evidence is approximate and rules used the full window.",
            "Partial-GPU dollars are a separate equal-share allocation, "
            "never added to machine waste or savings.",
            "Partial-GPU dollars require verified assigned inventory as well as a price; "
            "unverified containers retain time findings only. A price override cannot bypass this.",
            "Historical findings retain only PID, fixed program category and numeric evidence, "
            "never argv or usernames.",
        ],
    }
