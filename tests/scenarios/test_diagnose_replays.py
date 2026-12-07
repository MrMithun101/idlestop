from dataclasses import replace

import pytest

from idlestop.clock import FakeClock
from idlestop.config import Config
from idlestop.cost import PriceQuote, amount
from idlestop.diagnose import Diagnoser
from idlestop.gpu.mock import MockBackend, load_scenario, scenario_names


def replay(name, offset=0, interval=10, host_only=False):
    clock = FakeClock()
    config = Config.model_validate({"detection": {"sample_interval": interval}})
    backend = MockBackend(load_scenario(name), clock)
    diagnoser = Diagnoser(config)
    quote = PriceQuote(amount(2), "none", "synthetic test")
    clock.sleep(offset)
    findings = []
    while clock.monotonic() < min(backend.scenario.duration, 3600):
        batch = backend.batch()
        if host_only:
            batch = replace(
                batch,
                gpus=[
                    replace(
                        g,
                        processes=[
                            replace(p, cpu_percent=None, start_time_ticks=None) for p in g.processes
                        ],
                    )
                    for g in batch.gpus
                ],
            )
        window = diagnoser.update(batch, clock.monotonic(), quote)
        if window:
            findings.extend(f.kind for f in window.findings)
        clock.sleep(interval)
    return set(findings)


@pytest.mark.parametrize("name", scenario_names())
def test_all_scenario_diagnoses(name):
    findings = replay(name)
    expected = {
        "forgotten_jupyter": {"memory_holding"},
        "spiky_dataloader_bound": {"data_loading"},
        "multi_gpu_partial": {"partial_gpu"},
        "multi_gpu_staggered": {"partial_gpu"},
    }
    assert findings == expected.get(name, set())


@pytest.mark.parametrize("offset", range(10))
def test_spiky_owner_cpu_at_all_sampling_offsets(offset):
    assert replay("spiky_dataloader_bound", offset=offset) == {"data_loading"}


def test_spiky_one_second_and_host_cpu_alone_is_not_owner_evidence():
    assert replay("spiky_dataloader_bound", interval=1) == {"data_loading"}
    assert replay("spiky_dataloader_bound", host_only=True) == {"short_bursts"}
