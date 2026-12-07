from dataclasses import replace

import pytest

from idlestop.config import DetectionConfig
from idlestop.detector import Detector
from idlestop.policy import DryRunPolicy


def detector(**changes):
    config = DetectionConfig(**changes)
    return Detector(config, started_at=-config.startup_grace)


def warm(d, batch, until=1860, **kwargs):
    for t in range(0, until + 1, 10):
        result = d.update(batch(t, **kwargs), t)
    return result


def test_thresholds_and_window_endpoint(batch):
    d = detector()
    assert not warm(d, batch, 1850, gpu=5, mem=5).qualified
    result = d.update(batch(1860, gpu=5, mem=5), 1860)
    assert result.qualified and result.idle_fraction == 1
    assert not d.update(batch(1870, gpu=6), 1870).qualified
    assert not d.update(batch(1880, mem=6), 1880).current_idle
    assert d.history_start == 1870


def test_single_active_sample_tolerated_before_qualification(batch):
    d = detector()
    for t in range(0, 1861, 10):
        result = d.update(batch(t, gpu=70 if t == 900 else 0), t)
    assert result.qualified
    assert result.idle_fraction == pytest.approx(179 / 180)


def test_idle_fraction_exact_boundary(batch):
    for n, expected in [(9, True), (10, False)]:
        d = detector()
        active = {100 + i * 100 for i in range(n)}
        for t in range(0, 1861, 10):
            result = d.update(batch(t, gpu=70 if t in active else 0), t)
        assert result.qualified is expected


@pytest.mark.parametrize("seconds,reset", [(60, False), (61, True)])
def test_continuous_active_burst_exact_edge(batch, seconds, reset):
    d = detector(sample_interval="1s")
    for t in range(1000):
        d.update(batch(t), t)
    for t in range(1000, 1000 + seconds + 1):
        result = d.update(batch(t, gpu=90), t)
    assert not result.qualified
    assert (d.history_start == 1000 + seconds) is reset


@pytest.mark.parametrize(
    "changes",
    [
        {"gpus": []},
        {"errors": ("NVML failed",)},
        {"host": None},
        {"host_valid": False},
        {"expected_uuids": frozenset({"GPU-missing"})},
        {"inventory_complete": False},
    ],
)
def test_missing_data_is_unknown_after_idle(batch, changes):
    d = detector()
    assert warm(d, batch).qualified
    result = d.update(batch(1870, **changes), 1870)
    assert not result.known and not result.qualified and d.history_start is None
    assert not d.update(batch(1880), 1880).qualified


def test_invalid_measurement_duplicate_gpu_and_multi_gpu(batch):
    for gpu in (-1, 101):
        assert not warm(detector(), batch, gpu=gpu).known
    d = detector()
    b = batch(0)
    assert not warm(d, lambda t: replace(b, ts=t, gpus=b.gpus * 2)).known
    other = replace(b.gpus[0], uuid="GPU-1", index=1, util_gpu=90)

    def make(t):
        return replace(
            batch(t), gpus=[b.gpus[0], other], expected_uuids=frozenset({"GPU-0", "GPU-1"})
        )

    assert not warm(detector(), make).qualified


@pytest.mark.parametrize(
    "changes",
    [
        {"util_gpu": None},
        {"util_gpu": float("nan")},
        {"util_mem": True},
        {"mem_total_mb": float("inf")},
        {"mem_total_mb": 0},
        {"mem_used_mb": -1},
    ],
)
def test_malformed_gpu_evidence_cancels_qualification_without_nonfinite_summary(batch, changes):
    d = detector()
    assert warm(d, batch).qualified
    reading = batch(1870)
    reading = replace(reading, gpus=[replace(reading.gpus[0], **changes)])
    result = d.update(reading, 1870)
    assert not result.known and not result.qualified and not result.current_idle
    assert result.avg_util == 0 and d.history_start is None


def test_network_threshold_rx_plus_tx_and_time_weighting(batch):
    assert not warm(detector(), batch, rx=3, tx=2).qualified
    assert warm(detector(), batch, rx=4.99).qualified
    d = detector(sample_interval="30s")
    d.update(batch(0, rx=10), 0)
    d.update(batch(30, rx=10), 30)
    result = d.update(batch(60, rx=0), 60)
    assert result.net_mbps == 5 and not result.current_idle
    result = d.update(batch(75, rx=0), 75)
    assert result.net_mbps == 2.5


def test_network_bad_counters_clock_gap_and_duplicate_time(batch):
    d = detector()
    assert warm(d, batch).qualified
    assert not d.update(batch(1900), 1900).known
    assert not d.update(batch(1900), 1900).known
    assert not warm(detector(), batch, rx=float("nan")).known
    assert not warm(detector(), batch, rx=-1).known


def test_pause_and_startup_do_not_accumulate_history(batch):
    d = Detector(DetectionConfig(), started_at=0)
    assert not warm(d, batch, 2990).qualified
    assert d.update(batch(3000), 3000).qualified
    assert not d.update(batch(3010), 3010, paused=True).qualified
    assert not d.update(batch(3020), 3020).qualified
    assert d.history_start == 3020


def test_process_keepalive_and_missing_process_visibility(batch):
    d = detector(keepalive_processes=[r"train\.py"])
    result = warm(
        d,
        lambda t: replace(
            batch(t), host=replace(batch(t).host, process_cmdlines=["python train.py"])
        ),
    )
    assert not result.current_idle and "process" in result.reason
    assert not warm(detector(keepalive_processes=["train"]), batch, process_visibility=False).known
    assert warm(detector(), batch, process_visibility=False).qualified


def test_policy_transitions_once_per_period_and_rejects_enforce(batch):
    policy = DryRunPolicy()
    d = detector()
    active = d.update(batch(0), 0)
    assert policy.update(active, 0) is None
    idle = warm(detector(), batch)
    event = policy.update(idle, 1860)
    assert event.from_state == "ACTIVE" and event.to_state == "IDLE"
    assert policy.update(idle, 1870) is None
    event = policy.update(active, 1880)
    assert event.to_state == "ACTIVE"
    with pytest.raises(ValueError, match="EnforcePolicy"):
        DryRunPolicy(enforce=True)
