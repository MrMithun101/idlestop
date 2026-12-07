"""Bounded full-CLI/daemon Vast RSS smoke; blocked network and synthetic HTTP only."""

from __future__ import annotations

import json
import os
import resource
import socket
import sys
import tempfile
import time
from pathlib import Path


def main() -> None:
    def deny_network(*args, **kwargs):
        raise AssertionError("Vast memory smoke must never access a network")

    socket.socket.connect = deny_network
    import httpx

    from idlestop import __version__
    from idlestop.cli import app
    from idlestop.clock import FakeClock
    from idlestop.config import Config
    from idlestop.daemon import Daemon
    from idlestop.providers.select import select_provider
    from idlestop.storage import Storage

    calls: list[str] = []

    def synthetic_http(self, request):
        assert str(request.url) == "https://console.vast.ai/api/v0/instances/123456/"
        assert request.headers["Authorization"] == "Bearer synthetic-memory-key"
        calls.append(request.method)
        if request.method == "GET":
            payload = {
                "instances": {
                    "id": 123456,
                    "num_gpus": 1,
                    "actual_status": "running",
                    "intended_status": "running",
                    "cur_state": "running",
                    "next_state": "running",
                }
            }
        else:
            assert request.method == "PUT" and json.loads(request.content) == {"state": "stopped"}
            payload = {"success": True}
        return httpx.Response(200, json=payload, request=request)

    httpx.HTTPTransport.handle_request = synthetic_http
    os.environ["CONTAINER_ID"] = "123456"
    os.environ["VAST_CONTAINERLABEL"] = "synthetic-memory-marker"
    os.environ["IDLESTOP_MEMORY_AUTH"] = "synthetic-memory-key"

    class YieldingClock(FakeClock):
        def sleep(self, seconds):
            super().sleep(seconds)
            time.sleep(0.002)  # Allow the actual provider worker to complete.

    config = Config(
        enforce=True,
        provider="vast",
        price_per_hour=2,
        providers={"vast": {"api_key_env": "IDLESTOP_MEMORY_AUTH"}},
        detection={"startup_grace": 1, "idle_window": 10},
        action={"cancel_window": 1},
    )
    with tempfile.TemporaryDirectory(prefix="idlestop-vast-memory-") as directory:
        home = Path(directory)
        # Explicit injection is a verification seam, never CLI mock enforcement.
        Daemon(
            home,
            config,
            YieldingClock(),
            mock="forgotten_jupyter",
            provider=select_provider(config),
        ).run(max_samples=100, use_signals=False)
        db = Storage(home)
        try:
            assert db.read_status()["state"] == "STOPPED"
            assert len(db.stop_estimates(0, float("inf"))) == 1
        finally:
            db.close()
    assert calls == ["GET", "GET", "PUT"], calls
    value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    peak = int(value if sys.platform == "darwin" else value * 1024)
    if sys.platform.startswith("linux"):
        high_water = next(
            line
            for line in Path("/proc/self/status").read_text().splitlines()
            if line.startswith("VmHWM:")
        )
        peak = max(peak, int(high_water.split()[1]) * 1024)
    print(
        json.dumps(
            {
                "kind": "full CLI import + daemon/action worker; synthetic Vast HTTP/telemetry",
                "version": __version__,
                "platform": sys.platform,
                "python": sys.version,
                "cli_command_count": len(app.registered_commands),
                "peak_rss_bytes": peak,
                "resident_limit_bytes": 60_000_000,
                "resident_budget_pass": peak < 60_000_000,
                "http_methods": calls,
                "network": "blocked; no live cloud request",
                "cpu_duration_benchmark": False,
                "live_acceptance": False,
            },
            indent=2,
        )
    )
    assert peak < 60_000_000


if __name__ == "__main__":
    main()
