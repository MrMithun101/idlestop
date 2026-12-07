import socket

import pytest

from idlestop.clock import FakeClock
from idlestop.config import DetectionConfig
from idlestop.detector import Detector
from idlestop.gpu.mock import MockBackend, load_scenario, scenario_names
from idlestop.policy import DryRunPolicy


def replay(name, interval=10, offset=0):
    scenario = load_scenario(name)
    clock = FakeClock()
    backend = MockBackend(scenario, clock)
    config = DetectionConfig(
        sample_interval=interval, keepalive_processes=scenario.keepalive_processes
    )
    detector = Detector(config, clock.monotonic())
    policy = DryRunPolicy()
    pause_until = 0
    events = sorted(scenario.events, key=lambda e: e.at)
    transitions = []
    clock.sleep(offset)
    while clock.monotonic() < scenario.duration:
        while events and events[0].at <= clock.monotonic():
            event = events.pop(0)
            if event.command == "pause":
                pause_until = clock.monotonic() + event.duration
            elif event.command == "resume":
                pause_until = 0
            detector.reset()
        result = detector.update(
            backend.batch(), clock.monotonic(), paused=clock.monotonic() < pause_until
        )
        transition = policy.update(result, clock.time())
        if transition is not None:
            transitions.append((clock.monotonic(), transition))
        clock.sleep(interval)
    backend.close()
    return transitions


@pytest.mark.parametrize("name", scenario_names())
def test_required_scenarios(name, monkeypatch):
    def no_network(*args, **kwargs):
        raise AssertionError("mock replay attempted network access")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    events = replay(name)
    idle = [t for t, e in events if e.to_state == "IDLE"]
    expect = load_scenario(name).expect
    assert bool(idle) is expect.idle
    if expect.first_idle_seconds:
        assert expect.first_idle_seconds[0] <= idle[0] <= expect.first_idle_seconds[1]
    assert all(e.to_state in ("ACTIVE", "IDLE") for _, e in events)


@pytest.mark.parametrize("offset", range(10))
def test_spiky_multiple_sampling_offsets(offset):
    assert replay("spiky_dataloader_bound", offset=offset) == []


def test_spiky_one_second_cadence_and_exact_signal_mean():
    assert replay("spiky_dataloader_bound", interval=1) == []
    clock = FakeClock()
    backend = MockBackend(load_scenario("spiky_dataloader_bound"), clock)
    values = []
    for _ in range(14):
        values.append(backend.batch().gpus[0].util_gpu)
        clock.sleep(1)
    assert sum(values) / len(values) == 25


def test_mock_deterministic_and_unknown_scenario():
    clock = FakeClock()
    backend = MockBackend(load_scenario("active_training"), clock)
    assert backend.batch() == backend.batch()
    with pytest.raises(ValueError, match="Unknown scenario"):
        load_scenario("../config")
    clock.sleep(backend.scenario.duration + 1)
    assert backend.batch().gpus[0].util_gpu > 5


def test_staggered_handoffs_keep_inventory_and_a_busy_peer():
    scenario = load_scenario("multi_gpu_staggered")
    clock = FakeClock()
    backend = MockBackend(scenario, clock)
    points = sorted(
        {
            t
            for boundary in range(1200, int(scenario.duration), 1200)
            for t in (boundary - 10, boundary, boundary + 10)
        }
    )
    for t in points:
        clock.sleep(t - clock.monotonic())
        reading = backend.batch()
        assert reading.expected_uuids == frozenset({"GPU-MOCK-0", "GPU-MOCK-1"})
        assert [(g.index, g.uuid) for g in reading.gpus] == [(0, "GPU-MOCK-0"), (1, "GPU-MOCK-1")]
        busy = [g.index for g in reading.gpus if g.util_gpu > 5 or g.util_mem > 5]
        assert busy == ([0] if (t // 1200) % 2 == 0 else [1])
        assert reading.inventory_complete and not reading.errors
    backend.close()
