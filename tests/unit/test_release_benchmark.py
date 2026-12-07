import copy
import runpy
from pathlib import Path

import pytest


@pytest.fixture
def validate(monkeypatch):
    scripts = Path(__file__).resolve().parents[2] / "scripts"
    monkeypatch.syspath_prepend(str(scripts))
    return runpy.run_path(str(scripts / "verify_release_benchmark.py"))["validate"]


def measurement(seconds=1801, cpu=1):
    return {
        "versions": {"idlestop": "0.1.1"},
        "installed_distribution_version": "0.1.1",
        "elapsed_seconds": seconds,
        "cpu_seconds": cpu,
        "cpu_percent_of_one_core": cpu / seconds * 100,
        "cpu_budget_pass": cpu / seconds * 100 < 1,
        "peak_rss_bytes": 42_000_000,
        "rusage_peak_rss_bytes": 42_000_000,
        "rss_budget_pass": True,
        "scenario": "training_then_forgotten",
        "gpu_count": 1,
        "sample_interval_seconds": 10,
        "qualifies_as_30_minute_measurement": seconds >= 1800,
        "rss_samples": [
            {"elapsed": 0.01, "rss_bytes": 10_000_000},
            {"elapsed": seconds - 0.1, "rss_bytes": 41_000_000},
        ],
    }


def test_actual_duration_and_counters_qualify_release(validate):
    validate(measurement(), "0.1.1", 1800, False)


@pytest.mark.parametrize(
    "changes",
    [
        {"elapsed_seconds": 1799},
        {"cpu_percent_of_one_core": 0.00001},
        {"cpu_seconds": 0},
        {"cpu_seconds": float("nan")},
        {"peak_rss_bytes": 61_000_000},
        {"peak_rss_bytes": 43_000_000},
        {"rss_samples": []},
        {"rss_samples": [{"elapsed": 2000, "rss_bytes": 1}]},
        {"qualifies_as_30_minute_measurement": False},
        {"cpu_budget_pass": False},
        {"installed_distribution_version": "0.1.0"},
        {"versions": {"idlestop": "0.1.0"}},
        {"scenario": "different-workload"},
    ],
)
def test_short_stale_inconsistent_or_missing_evidence_blocks_release(validate, changes):
    result = copy.deepcopy(measurement())
    result.update(changes)
    with pytest.raises(AssertionError):
        validate(result, "0.1.1", 1800, False)


def test_consistent_over_budget_cpu_still_blocks(validate):
    with pytest.raises(AssertionError):
        validate(measurement(cpu=90), "0.1.1", 1800, False)


def test_short_smoke_is_allowed_only_explicitly_and_cannot_pass_release(validate):
    result = measurement(seconds=2.5, cpu=0.2)
    validate(result, "0.1.1", 2, True)  # Startup CPU is deliberately above the release budget.
    with pytest.raises(AssertionError):
        validate(result, "0.1.1", 2, False)
