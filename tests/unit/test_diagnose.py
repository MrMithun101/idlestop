import json
from dataclasses import replace

import pytest
from pydantic import ValidationError

from idlestop.config import Config
from idlestop.cost import PriceQuote, amount
from idlestop.diagnose import Diagnoser, GpuEvidence, ProcessEvidence, evaluate
from idlestop.gpu.base import GpuProcess


def facts(**changes):
    return GpuEvidence.model_validate(
        {
            "uuid": "GPU-0",
            "index": 0,
            "observed_seconds": 300,
            "idle_seconds": 300,
            "processes": [
                {
                    "pid": 123,
                    "present_seconds": 300,
                    "holding_idle_seconds": 300,
                    "max_memory_mb": 20480,
                }
            ],
            **changes,
        }
    )


def kinds(evidence, config=None):
    return [f.kind for f in evaluate(evidence, 300, config or Config())]


def test_memory_holding_sustained_evidence_and_exact_thresholds():
    assert kinds(facts()) == ["memory_holding"]
    exact = facts(
        idle_seconds=270,
        processes=[ProcessEvidence(pid=123, holding_idle_seconds=270, max_memory_mb=256)],
    )
    assert kinds(exact) == ["memory_holding"]
    assert kinds(facts(processes=[])) == []
    assert kinds(facts(processes=[ProcessEvidence(pid=123, max_memory_mb=255)])) == []
    assert kinds(facts(idle_seconds=269.99)) == []
    assert kinds(facts(processes_truncated=True)) == []
    assert kinds(facts(), Config.model_validate({"diagnosis": {"holding_memory_mb": 30000}})) == []


def test_cpu_correlation_precedence_and_no_host_cpu_substitute():
    evidence = facts(
        idle_seconds=180,
        util_percent_seconds=300 * 25,
        short_cycles=3,
        processes=[ProcessEvidence(pid=123, start_time_ticks=42, cpu_high_seconds=150)],
    )
    assert kinds(evidence) == ["data_loading"]
    evidence.processes[0].cpu_high_seconds = 149.99
    assert kinds(evidence) == ["short_bursts"]
    evidence.processes[0].cpu_high_seconds = 300
    evidence.processes[0].start_time_ticks = None
    assert kinds(evidence) == ["short_bursts"]
    evidence.processes[0].start_time_ticks = 42
    evidence.util_percent_seconds = 300 * 40.01
    assert kinds(evidence) == ["short_bursts"]
    evidence.short_cycles = 2
    assert kinds(evidence) == []


def test_partial_gpu_needs_simultaneously_busy_peer_and_coverage():
    evidence = facts(processes=[], idle_seconds=240, partial_idle_seconds=60)
    assert kinds(evidence) == ["partial_gpu"]
    evidence.partial_idle_seconds = 59.99
    assert kinds(evidence) == []
    evidence.partial_idle_seconds = 60
    evidence.observed_seconds = 239.99
    assert kinds(evidence) == []
    assert evaluate(facts(), 299, Config()) == []


def run_window(batch, config=None, modify=lambda b: b, end=300, step=10):
    engine = Diagnoser(config or Config())
    quote = PriceQuote(amount(2), "none", "synthetic test")
    windows = []
    for tick in range(0, end + 1, step):
        b = batch(tick)
        b = replace(
            b,
            gpus=[
                replace(
                    b.gpus[0],
                    processes=[
                        GpuProcess(
                            123,
                            "python --token=PRIVATE_SENTINEL",
                            "PRIVATE_USER",
                            20480,
                            None,
                            None,
                            "python",
                        )
                    ],
                )
            ],
        )
        window = engine.update(modify(b), tick, quote)
        if window:
            windows.append(window)
    return engine, windows


@pytest.mark.parametrize("changes", [{"mem_total_mb": float("inf")}, {"util_mem": True}])
def test_invalid_gpu_evidence_does_not_create_historical_findings(batch, changes):
    _, windows = run_window(
        batch,
        modify=lambda b: replace(b, gpus=[replace(b.gpus[0], **changes)]),
    )
    assert len(windows) == 1
    assert windows[0].gpus[0].observed_seconds == 0 and not windows[0].findings


def test_streaming_windows_no_raw_identity_and_no_duplicate_samples(batch):
    engine, windows = run_window(batch, end=600)
    assert len(windows) == 2
    assert [(w.start, w.end) for w in windows] == [(0, 300), (300, 600)]
    assert windows[0].gpus[0].observed_seconds == 300
    assert windows[0].findings[0].kind == "memory_holding"
    assert "PRIVATE" not in json.dumps([w.model_dump() for w in windows])
    assert len(engine.gpus) == 1 and len(engine.gpus["GPU-0"].owners) == 0
    assert engine.completed_quote.hourly == 2


def test_unknown_gaps_and_driver_errors_never_fill_diagnosis_time(batch):
    def missing(b):
        return replace(b, errors=("unknown",)) if b.ts in (100, 110, 120, 130) else b

    _, windows = run_window(batch, modify=missing)
    assert windows[0].gpus[0].observed_seconds == 250
    _, windows = run_window(
        batch, modify=lambda b: replace(b, errors=("unknown",)) if 100 <= b.ts <= 150 else b
    )
    assert not windows[0].findings
    engine, _ = run_window(batch, end=200)
    quote = PriceQuote(amount(2), "none", "synthetic test")
    window = engine.update(batch(10000), 10000, quote)
    assert window.gpus[0].observed_seconds == 200 and not window.findings
    assert engine.start_tick == 10000


@pytest.mark.parametrize(
    "change",
    [
        {"ts": 99999},
        {"expected_uuids": frozenset({"GPU-other"})},
        {"inventory_complete": False},
        {"errors": ("failed",)},
    ],
)
def test_invalid_observations_withhold_findings(batch, change):
    _, windows = run_window(batch, modify=lambda b: replace(b, **change))
    assert all(not w.findings for w in windows)


def test_clock_price_inventory_changes_restart_evidence(batch):
    engine, _ = run_window(batch, end=200)
    quote = PriceQuote(amount(3), "none", "changed synthetic price")
    assert engine.update(batch(210), 210, quote) is None
    assert engine.start_tick == 210
    assert engine.update(batch(220), 210, quote) is None
    assert engine.start_wall == 220
    assert engine.update(replace(batch(230), ts=90000), 220, quote) is None
    assert engine.start_wall == 90000
    g = replace(batch(230).gpus[0], index=2)
    assert engine.update(replace(batch(230), gpus=[g]), 230, quote) is None
    assert engine.gpus["GPU-0"].evidence.index == 2


def test_disabled_and_bad_timestamp_are_safe(batch):
    engine = Diagnoser(Config.model_validate({"diagnosis": {"enabled": False}}))
    quote = PriceQuote(None, "none", "unknown")
    assert engine.update(batch(0), 0, quote) is None and not engine.gpus
    engine = Diagnoser(Config())
    assert engine.update(batch(0), float("nan"), quote) is None


def test_cycle_counts_require_bracketed_short_bursts_and_unknown_breaks(batch):
    def signal(b):
        gpu = 70 if int(b.ts) % 40 in (10, 20) else 0
        return replace(b, gpus=[replace(b.gpus[0], util_gpu=gpu)])

    _, windows = run_window(batch, modify=signal)
    assert windows[0].gpus[0].short_cycles >= 3
    assert windows[0].findings[0].kind == "short_bursts"
    config = Config.model_validate({"diagnosis": {"max_busy_burst": "10s"}})
    _, windows = run_window(batch, config=config, modify=signal)
    assert not windows[0].findings


@pytest.mark.parametrize(
    "data",
    [
        {"diagnosis": {"min_cycles": 0}},
        {"diagnosis": {"window": "1s"}},
        {"diagnosis": {"min_coverage": 1.1}},
        {"diagnosis": {"cpu_threshold": float("inf")}},
        {"diagnosis": {"holding_memory_mb": True}},
    ],
)
def test_diagnosis_config_validation(data):
    with pytest.raises(ValidationError):
        Config.model_validate(data)


def test_fractional_window_boundary_split_and_verification_change_reset(batch):
    config = Config.model_validate({"detection": {"sample_interval": "7s"}})
    engine, windows = run_window(batch, config=config, end=315, step=7)
    assert windows[0].gpus[0].observed_seconds == 300
    assert engine.gpus["GPU-0"].evidence.observed_seconds == 15
    quote = PriceQuote(amount(2), "none", "synthetic test")
    assert engine.update(batch(322), 322, quote, inventory_verified=True) is None
    assert engine.start_tick == 322 and engine.inventory_verified


def test_owner_bound_invalid_values_and_duplicate_membership(batch):
    def many(b):
        p = GpuProcess(123, None, None, 20480, float("nan"), None, "PRIVATE")
        owners = [replace(p, pid=n) for n in range(1, 130)]
        owners += [owners[0], replace(p, pid=0), replace(p, start_time_ticks=-1)]
        return replace(b, gpus=[replace(b.gpus[0], processes=owners)])

    _, windows = run_window(batch, modify=many)
    gpu = windows[0].gpus[0]
    assert len(gpu.processes) == 128 and gpu.processes_truncated and not windows[0].findings
    assert all(p.cpu_known_seconds == 0 and p.program is None for p in gpu.processes)
    assert all(p.present_seconds == 300 for p in gpu.processes)
