"""Real mock daemon with attribution, then real exporter child; local HTTP only."""

import json
import resource
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

from idlestop import __version__
from idlestop.cli import app
from idlestop.clock import FakeClock
from idlestop.config import Config
from idlestop.daemon import Daemon
from idlestop.gpu.mock import MockBackend, Process, load_scenario
from idlestop.reporting import build_report
from idlestop.storage import Storage


def peak_rss():
    value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (
        1 if sys.platform == "darwin" else 1024
    )
    if sys.platform.startswith("linux"):
        hwm = next(
            line
            for line in Path("/proc/self/status").read_text().splitlines()
            if line.startswith("VmHWM:")
        )
        value = max(value, int(hwm.split()[1]) * 1024)
    return value


real_connect = socket.socket.connect
allowed_port = None


def local_only(connection, address):
    if not isinstance(address, tuple) or address[0] != "127.0.0.1" or address[1] != allowed_port:
        raise AssertionError("observability smoke attempted nonlocal HTTP")
    return real_connect(connection, address)


socket.socket.connect = local_only
with tempfile.TemporaryDirectory(prefix="idlestop-observability-memory-") as directory:
    home = Path(directory)
    clock = FakeClock(1700000000)
    scenario = load_scenario("forgotten_jupyter")
    scenario.segments[0].processes[0].uid = 1000
    scenario.segments[0].processes.append(
        Process(pid=5678, name="python synthetic.py", uid=2000, mem_used_mb=512)
    )
    scenario.segments[0].mem_used_mb = 22000
    config = Config.model_validate(
        {"provider": "none", "price_per_hour": 2, "attribution": {"enabled": True}}
    )
    Daemon(home, config, clock, mock="forgotten_jupyter", backend=MockBackend(scenario, clock)).run(
        max_samples=361, use_signals=False
    )
    db = Storage(home)
    report = build_report(db, "all", clock.time())
    shares = {u["uid"]: u["gpu_seconds"] for u in report["user_attribution"]}
    assert shares == {1000: 1800, 2000: 1800}, shares
    assert report["estimated_waste_dollars"] == "0.33"
    before = db.metric_totals()
    monitor_peak = peak_rss()
    with socket.socket() as reserved:
        reserved.bind(("127.0.0.1", 0))
        allowed_port = reserved.getsockname()[1]
    child = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "idlestop",
            "exporter",
            "--home",
            str(home),
            "--port",
            str(allowed_port),
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        with httpx.Client(trust_env=False, timeout=1) as client:
            deadline = time.monotonic() + 10
            while True:
                try:
                    response = client.get(f"http://127.0.0.1:{allowed_port}/metrics")
                    response.raise_for_status()
                    break
                except httpx.HTTPError:
                    assert child.poll() is None and time.monotonic() < deadline, (
                        "exporter failed to start"
                    )
                    time.sleep(0.05)
            assert "idlestop_idle_seconds_total 600" in response.text
            assert "uid" not in response.text and "PRIVATE" not in response.text
            assert db.metric_totals() == before
    finally:
        child.terminate()
        try:
            child.wait(timeout=3)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait(timeout=3)
        db.close()
    assert child.returncode == 0, child.returncode
    exporter_peak = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss * (
        1 if sys.platform == "darwin" else 1024
    )
    result = {
        "kind": (
            "actual attributed mock daemon and real exporter child; "
            "RSS smoke, not CPU-duration benchmark"
        ),
        "idlestop_version": __version__,
        "cli_command_count": len(app.registered_commands),
        "platform": sys.platform,
        "python": sys.version,
        "monitor_peak_rss_bytes": monitor_peak,
        "exporter_child_peak_rss_bytes": exporter_peak,
        "resident_limit_bytes": 60000000,
        "monitor_budget_pass": monitor_peak < 60000000,
        "exporter_budget_pass": exporter_peak < 60000000,
        "combined_peak_upper_bound_bytes": monitor_peak + exporter_peak,
        "combined_method": (
            "sum of separately observed monitor and child high-water marks, not simultaneous PSS"
        ),
        "child_measurement": (
            "RUSAGE_CHILDREN maximum; exporter dominates short process-identity helper on Mac"
        ),
        "synthetic_uid_gpu_seconds": shares,
        "metric_counters_unchanged": True,
        "network": (
            "only one allowed loopback exporter port; "
            "no configured provider, notifications or hooks"
        ),
    }
    print(json.dumps(result, indent=2))
    assert result["monitor_budget_pass"] and result["exporter_budget_pass"], (
        "Observability RSS exceeds 60 MB"
    )
