"""Measure a real CLI daemon, including startup, without psutil or a GPU."""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import os
import platform
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=float, default=1800)
    parser.add_argument("--output", type=Path, required=True)
    options = parser.parse_args()
    from idlestop import __version__

    # Editable metadata can lag the source checkout after a development version bump.
    # Record the code version actually loaded, separately from installed metadata.
    source_version = __version__
    distribution_version = importlib.metadata.version("idlestop")
    with tempfile.TemporaryDirectory(prefix="idlestop-benchmark-") as temporary:
        home = Path(temporary)
        command = [
            sys.executable,
            "-m",
            "idlestop",
            "start",
            "--foreground",
            "--mock",
            "training_then_forgotten",
            "--home",
            str(home),
        ]
        started = time.monotonic()
        wall_start = time.time()
        rss = []
        with (home / "stdout.log").open("wb") as stream:
            process = subprocess.Popen(command, stdout=stream, stderr=stream)
            try:
                while time.monotonic() - started < options.seconds:
                    # Do not use poll(): wait4 below must collect the child's own rusage.
                    ready, status, _ = os.wait4(process.pid, os.WNOHANG)
                    if ready:
                        process.returncode = os.waitstatus_to_exitcode(status)
                        raise RuntimeError((home / "stdout.log").read_text())
                    if sys.platform.startswith("linux"):
                        resident = int(Path(f"/proc/{process.pid}/statm").read_text().split()[1])
                        resident *= os.sysconf("SC_PAGE_SIZE")
                    else:
                        output = subprocess.run(
                            ["ps", "-p", str(process.pid), "-o", "rss="],
                            capture_output=True,
                            text=True,
                            check=True,
                        )
                        resident = int(output.stdout.strip()) * 1024
                    rss.append(
                        {
                            "elapsed": time.monotonic() - started,
                            "rss_bytes": resident,
                        }
                    )
                    if len(rss) == 2:
                        print(
                            f"Daemon running (pid {process.pid}); "
                            f"target measurement {options.seconds:g} seconds.",
                            flush=True,
                        )
                    time.sleep(min(10, max(0, options.seconds - (time.monotonic() - started))))
            finally:
                if process.returncode is None:
                    process.send_signal(signal.SIGTERM)
                    _, status, usage = os.wait4(process.pid, 0)
                    process.returncode = os.waitstatus_to_exitcode(status)
        elapsed = time.monotonic() - started
        if process.returncode != 0:
            raise RuntimeError((home / "stdout.log").read_text())
        factor = 1 if sys.platform == "darwin" else 1024
        rusage_peak = usage.ru_maxrss * factor
        peak = max(rusage_peak, max(item["rss_bytes"] for item in rss))
        cpu = (usage.ru_utime + usage.ru_stime) / elapsed * 100
        steady = [item["rss_bytes"] for item in rss if item["elapsed"] >= 60]
        result = {
            "wall_start": wall_start,
            "elapsed_seconds": elapsed,
            "platform": platform.platform(),
            "python": sys.version,
            "scenario": "training_then_forgotten",
            "gpu_count": 1,
            "sample_interval_seconds": 10,
            "cpu_seconds": usage.ru_utime + usage.ru_stime,
            "cpu_percent_of_one_core": cpu,
            "peak_rss_bytes": peak,
            "rusage_peak_rss_bytes": rusage_peak,
            "steady_rss_mean_bytes": sum(steady) / len(steady) if steady else None,
            "startup_rss_samples": rss[:6],
            "rss_samples": rss,
            "versions": {
                name: source_version if name == "idlestop" else importlib.metadata.version(name)
                for name in ("idlestop", "pydantic", "typer", "rich", "PyYAML", "nvidia-ml-py")
            },
            "installed_distribution_version": distribution_version,
            "qualifies_as_30_minute_measurement": elapsed >= 1800,
            "cpu_budget_pass": cpu < 1,
            "rss_budget_pass": peak < 60_000_000,
        }
        options.output.parent.mkdir(parents=True, exist_ok=True)
        options.output.write_text(json.dumps(result, indent=2) + "\n")
        print(json.dumps({k: v for k, v in result.items() if k != "rss_samples"}, indent=2))


if __name__ == "__main__":
    main()
