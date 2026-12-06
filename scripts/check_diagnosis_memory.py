"""Actual daemon/reports with synthetic diagnosis; RSS smoke, not a CPU-duration run."""

import json
import math
import resource
import socket
import sys
import tempfile
from pathlib import Path

from idlestop import __version__
from idlestop.cli import app
from idlestop.clock import FakeClock
from idlestop.config import Config
from idlestop.daemon import Daemon
from idlestop.gpu.mock import load_scenario
from idlestop.reporting import build_report
from idlestop.storage import Storage


def no_network(*args, **kwargs):
    raise AssertionError("diagnosis smoke attempted network")


socket.socket.connect = no_network
clock = FakeClock(1700000000)
with tempfile.TemporaryDirectory(prefix="idlestop-diagnosis-memory-") as directory:
    home = Path(directory)
    for name in ("spiky_dataloader_bound", "forgotten_jupyter", "multi_gpu_partial"):
        scenario = load_scenario(name)
        config = Config.model_validate({"price_per_hour": 2})
        Daemon(home, config, clock, mock=name).run(
            max_samples=math.ceil(scenario.duration / config.detection.sample_interval),
            use_signals=False,
        )
    db = Storage(home)
    report = build_report(db, "all", clock.time())
    found = {f["kind"] for f in report["findings"]}
    assert found == {"data_loading", "memory_holding", "partial_gpu"}, found
    assert report["estimated_waste_dollars"] == "8.33"
    assert report["estimated_saved_dollars"] == "0.00"
    partial = next(f for f in report["findings"] if f["kind"] == "partial_gpu")
    assert partial["estimated_allocated_idle_dollars"] == "5.92"
    windows = report["diagnosis_window_count"]
    db.close()
peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (
    1 if sys.platform == "darwin" else 1024
)
if sys.platform.startswith("linux"):
    hwm = next(
        line
        for line in Path("/proc/self/status").read_text().splitlines()
        if line.startswith("VmHWM:")
    )
    peak = max(peak, int(hwm.split()[1]) * 1024)
result = {
    "kind": (
        "actual daemon and reports; three accelerated diagnosis scenarios, "
        "not a CPU-duration benchmark"
    ),
    "idlestop_version": __version__,
    "cli_command_count": len(app.registered_commands),
    "platform": sys.platform,
    "python": sys.version,
    "peak_rss_bytes": peak,
    "limit_bytes": 60000000,
    "rss_budget_pass": peak < 60000000,
    "diagnosis_window_count": windows,
    "finding_kinds": sorted(found),
    "estimated_machine_waste_dollars": report["estimated_waste_dollars"],
    "separate_partial_gpu_allocation_dollars": partial["estimated_allocated_idle_dollars"],
    "network": "blocked; synthetic telemetry and no configured provider/channel/hook",
}
print(json.dumps(result, indent=2))
assert result["rss_budget_pass"], "Diagnosis resident RSS exceeds 60 MB"
