"""Gate a release on the final installed wheel's real-clock resource measurement.

Run inside the prepared unprivileged, externally network-disabled release image.
--smoke exercises the driver in CI without claiming release or CPU acceptance.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from verify_installed_release import verify_installed_files


def validate(result: dict[str, Any], version: str, seconds: float, smoke: bool) -> None:
    assert math.isfinite(seconds) and (1 <= seconds <= 30 if smoke else seconds >= 1800)
    assert result["versions"]["idlestop"] == version
    assert result["installed_distribution_version"] == version
    elapsed, cpu = float(result["elapsed_seconds"]), float(result["cpu_seconds"])
    percent = float(result["cpu_percent_of_one_core"])
    assert math.isfinite(elapsed) and elapsed >= seconds
    assert math.isfinite(cpu) and cpu > 0 and math.isfinite(percent)
    assert math.isclose(percent, cpu / elapsed * 100, rel_tol=1e-9, abs_tol=1e-12)
    assert result["cpu_budget_pass"] is (percent < 1)
    assert result["scenario"] == "training_then_forgotten"
    assert result["gpu_count"] == 1 and result["sample_interval_seconds"] == 10
    peak, usage = result["peak_rss_bytes"], result["rusage_peak_rss_bytes"]
    assert type(peak) is int and type(usage) is int and 0 < usage <= peak < 60_000_000
    samples = result["rss_samples"]
    assert isinstance(samples, list) and len(samples) >= (1 if smoke else 2)
    previous = -1.0
    for sample in samples:
        at, rss = float(sample["elapsed"]), sample["rss_bytes"]
        assert math.isfinite(at) and 0 <= at <= elapsed and previous < at
        assert type(rss) is int and 0 < rss <= peak
        previous = at
    assert peak == max(usage, max(s["rss_bytes"] for s in samples))
    assert result["rss_budget_pass"] is True
    assert result["qualifies_as_30_minute_measurement"] is (elapsed >= 1800)
    if not smoke:
        assert result["qualifies_as_30_minute_measurement"] is True
        assert result["cpu_budget_pass"] is True
        assert 0 <= percent < 1


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=float, default=1800)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    valid_seconds = 1 <= args.seconds <= 30 if args.smoke else args.seconds >= 1800
    if not math.isfinite(args.seconds) or not valid_seconds:
        parser.error("release needs >=1800 seconds; --smoke permits only 1–30 seconds")
    root = Path(__file__).resolve().parent
    manifest = json.loads((root / "release-manifest.json").read_text())
    package = verify_installed_files(root, manifest)
    assert not (root / "idlestop").exists(), "Benchmark context must not contain source imports"
    driver = root / "benchmark.py"
    with tempfile.TemporaryDirectory(prefix="idlestop-release-benchmark-") as temporary:
        output = Path(temporary) / "measurement.json"
        subprocess.run(
            [sys.executable, str(driver), "--seconds", str(args.seconds), "--output", str(output)],
            check=True,
            capture_output=True,
            text=True,
            timeout=args.seconds + 120,
        )
        result = json.loads(output.read_text())
    valid = True
    try:
        validate(result, manifest["version"], args.seconds, args.smoke)
    except (AssertionError, KeyError, TypeError, ValueError, OverflowError):
        valid = False
    verify_installed_files(root, manifest)
    print(
        json.dumps(
            {
                "kind": "release_resource_smoke" if args.smoke else "release_resource_gate",
                "release_gate_pass": valid and not args.smoke,
                "evidence_valid": valid,
                "requested_seconds": args.seconds,
                "version": manifest["version"],
                "source_commit": manifest["source_commit"],
                "wheel_sha256": manifest["wheel_sha256"],
                "driver_sha256": hashlib.sha256(driver.read_bytes()).hexdigest(),
                "installed_package": str(package),
                "uid": os.getuid(),
                "reviewed_files_verified_before_and_after": True,
                "scope": "one synthetic GPU, real CLI/clock, 10-second sampling; "
                "default diagnosis; "
                "no configured notifications or live providers",
                "measurement": result,
            },
            indent=2,
        )
    )
    if not valid:
        raise SystemExit("Invalid release resource evidence; publication must remain blocked")


if __name__ == "__main__":
    main()
