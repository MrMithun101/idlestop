import json

import pytest

from idlestop.clock import FakeClock
from idlestop.config import Config
from idlestop.daemon import Daemon
from idlestop.gpu.mock import load_scenario
from idlestop.reporting import build_report
from idlestop.storage import Storage


@pytest.mark.parametrize(
    "name,stops",
    [
        ("active_training", False),
        ("training_then_forgotten", True),
        ("epoch_gaps", False),
        ("model_download", False),
        ("forgotten_jupyter", True),
        ("spiky_dataloader_bound", False),
        ("boot_grace", False),
        ("multi_gpu_partial", False),
        ("multi_gpu_staggered", False),
        ("allowlisted_process", False),
        ("paused", True),
    ],
)
def test_all_enforced_scenarios_use_only_injected_fake_provider(
    tmp_path, fake_provider, inline_worker, name, stops
):
    definition = load_scenario(name)

    class BoundedClock(FakeClock):
        def sleep(self, seconds):
            super().sleep(seconds)
            if self.monotonic() >= definition.duration:
                daemon.stopping = True

    clock = BoundedClock(1_700_000_000)
    config = Config(
        enforce=True,
        provider="runpod",
        price_per_hour=2,
        detection={"keepalive_processes": definition.keepalive_processes},
    )
    provider = fake_provider()
    provider.count = definition.gpus
    database = Storage(tmp_path)
    for event in definition.events:
        database.request(event.command, clock.time() + event.at, event.duration)
    database.close()
    daemon = Daemon(tmp_path, config, clock, mock=name, provider=provider, worker=inline_worker())
    daemon.run(use_signals=False)
    assert provider.stops == ([False] if stops else [])
    events = [json.loads(line) for line in (tmp_path / "events.jsonl").read_text().splitlines()]
    warnings = [
        event
        for event in events
        if event["to_state"] == "WARNING" and event["from_state"] != "WARNING"
    ]
    assert len(warnings) == int(stops)
    if name == "training_then_forgotten":
        accepted = next(event for event in events if event["to_state"] == "STOPPED")
        elapsed_from_idle = accepted["ts"] - 1_700_000_000 - 7200
        assert 30 * 60 <= elapsed_from_idle <= 45 * 60
    database = Storage(tmp_path)
    report = build_report(database, "all", clock.time())
    assert report["estimated_waste_dollars"] == ("0.33" if stops else "0.00")
    assert report["estimated_saved_dollars"] == ("24.00" if stops else "0.00")
    assert report["estimated_would_have_saved_dollars"] == "0.00"
    database.close()
