"""Real Prometheus, real HTTP, synthetic SQLite snapshot; run with network none."""

import json
import math
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
import yaml

from idlestop import __version__
from idlestop.cost import PriceQuote, amount
from idlestop.policy import Transition
from idlestop.storage import Storage

# Official config, text validator and query API, checked 2026-12-06:
# https://prometheus.io/docs/prometheus/latest/configuration/configuration/#scrape_config
# https://prometheus.io/docs/prometheus/latest/command-line/promtool/
# https://prometheus.io/docs/prometheus/latest/querying/api/#instant-queries


def wait_for(work, children):
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if any(child.poll() is not None for child in children):
            raise AssertionError("local exporter or Prometheus exited unexpectedly")
        try:
            result = work()
            if result is not None:
                return result
        except (httpx.HTTPError, ValueError, KeyError, IndexError):
            pass
        time.sleep(0.1)
    raise AssertionError("local Prometheus scrape did not become ready within 20 seconds")


def main():
    prometheus = shutil.which("prometheus")
    promtool = shutil.which("promtool")
    assert prometheus and promtool, "Use tests/integration/Prometheus.Dockerfile"
    version = subprocess.run(
        [prometheus, "--version"], capture_output=True, text=True, check=True
    ).stdout.splitlines()[0]
    children = []
    with tempfile.TemporaryDirectory(prefix="idlestop-real-scrape-") as directory:
        root = Path(directory)
        home = root / "home"
        db = Storage(home)
        start = time.time() - 20
        db.advance_idle(start, 0, True, 10)
        db.record_transition(
            Transition(start, "ACTIVE", "IDLE", "synthetic", 30, 0, 0),
            PriceQuote(amount(2), "none", "synthetic whole-machine rate"),
        )
        db.advance_idle(start + 10, 10, True, 10)
        db.record_transition(Transition(start + 10, "IDLE", "ACTIVE", "synthetic", 0, 75, 0))
        db.write_status(
            {
                "ts": time.time(),
                "monitor_running": True,
                "known": True,
                "state": "ACTIVE",
                "sample_interval": 10,
                "gpus": [{"uuid": "GPU-SYNTHETIC", "util_gpu": 75}],
                "provider_description": "PRIVATE_SENTINEL_NOT_A_REAL_SECRET",
            }
        )
        before = db.metric_totals()
        config = yaml.safe_load(
            (Path(__file__).resolve().parent.parent / "docs/prometheus.yml").read_text()
        )
        config["global"]["scrape_interval"] = "1s"
        config["global"]["scrape_timeout"] = "1s"
        path = root / "prometheus.yml"
        path.write_text(yaml.safe_dump(config))
        subprocess.run([promtool, "check", "config", str(path)], check=True, capture_output=True)
        try:
            with (root / "exporter.log").open("wb") as out:
                children.append(
                    subprocess.Popen(
                        [
                            sys.executable,
                            "-m",
                            "idlestop",
                            "exporter",
                            "--home",
                            str(home),
                            "--port",
                            "9877",
                        ],
                        stdin=subprocess.DEVNULL,
                        stdout=out,
                        stderr=out,
                    )
                )
            with httpx.Client(trust_env=False, timeout=1) as client:

                def exposed():
                    response = client.get("http://127.0.0.1:9877/metrics")
                    response.raise_for_status()
                    return response.text

                text = wait_for(exposed, children)
                assert "PRIVATE" not in text and "uid" not in text
                subprocess.run(
                    [promtool, "check", "metrics"],
                    input=text,
                    text=True,
                    capture_output=True,
                    check=True,
                )
                with (root / "prometheus.log").open("wb") as out:
                    children.append(
                        subprocess.Popen(
                            [
                                prometheus,
                                "--config.file=" + str(path),
                                "--storage.tsdb.path=" + str(root / "tsdb"),
                                "--web.listen-address=127.0.0.1:9090",
                                "--log.level=error",
                            ],
                            stdin=subprocess.DEVNULL,
                            stdout=out,
                            stderr=out,
                        )
                    )

                def query(expression):
                    response = client.get(
                        "http://127.0.0.1:9090/api/v1/query", params={"query": expression}
                    )
                    response.raise_for_status()
                    result = response.json()["data"]["result"]
                    return None if not result else float(result[0]["value"][1])

                def scrape_ready():
                    value = query('up{job="idlestop"}')
                    return value if value == 1 else None

                up = wait_for(scrape_ready, children)
                gpu = wait_for(
                    lambda: query('idlestop_gpu_utilization{gpu="GPU-SYNTHETIC"}'), children
                )
                idle = query("idlestop_idle_seconds_total")
                cost = query("idlestop_estimated_waste_dollars_total")
                assert up == 1 and gpu == 75 and idle == 10
                assert math.isclose(cost, 10 * 2 / 3600, rel_tol=1e-10)
                assert query("idlestop_stops_total") == 0
                assert db.metric_totals() == before
                print(
                    json.dumps(
                        {
                            "kind": "real isolated Prometheus scrape of synthetic persisted data",
                            "idlestop_version": __version__,
                            "prometheus_version": version,
                            "promtool_checks": "config and metrics passed",
                            "up": up,
                            "gpu_utilization_percent": gpu,
                            "idle_seconds_total": idle,
                            "estimated_waste_dollars_total": cost,
                            "stops_total": 0,
                            "database_counters_unchanged": True,
                            "network": "loopback only; container network disabled",
                            "physical_gpu_or_provider_claim": False,
                        },
                        indent=2,
                    )
                )
        finally:
            for child in reversed(children):
                if child.poll() is None:
                    child.terminate()
            for child in reversed(children):
                try:
                    child.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait(timeout=3)
            db.close()


if __name__ == "__main__":
    main()
