"""RSS smoke check with real CLI imports and fully mocked HTTP transport. No network."""

import json
import os
import resource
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
from idlestop.storage import Storage

# Synthetic endpoints; replace the actual transport before any send. No network.
httpx.HTTPTransport.handle_request = lambda self, request: httpx.Response(200, text="ok")
os.environ["MEMORY_TEST_SLACK"] = "https://hooks.slack.com/services/TFAKE/BFAKE/NOT_A_REAL_WEBHOOK"
os.environ["MEMORY_TEST_DISCORD"] = (
    "https://discord.com/api/webhooks/000000000000000001/NOT_A_REAL_WEBHOOK"
)
os.environ["MEMORY_TEST_NTFY"] = "test-topic-not-real"


class YieldingClock(FakeClock):
    def sleep(self, seconds):
        super().sleep(seconds)
        if self.monotonic() >= 3000:
            time.sleep(0.005)


with tempfile.TemporaryDirectory(prefix="idlestop-phase2-memory-") as directory:
    home = Path(directory)
    config = Config.model_validate(
        {
            "price_per_hour": 2,
            "notify": {
                "slack_webhook_env": "MEMORY_TEST_SLACK",
                "discord_webhook_env": "MEMORY_TEST_DISCORD",
                "ntfy_topic_env": "MEMORY_TEST_NTFY",
            },
        }
    )
    Daemon(home, config, YieldingClock(), mock="forgotten_jupyter").run(
        max_samples=330, use_signals=False
    )
    db = Storage(home)
    statuses = {
        row[0]: row[1]
        for row in db.connection.execute("SELECT channel,status FROM notification_attempts")
    }
    db.close()
    assert statuses == {"slack": "sent", "discord": "sent", "ntfy": "sent"}, statuses
peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (
    1 if sys.platform == "darwin" else 1024
)
if sys.platform.startswith("linux"):
    high_water = next(
        line
        for line in Path("/proc/self/status").read_text().splitlines()
        if line.startswith("VmHWM:")
    )
    peak = max(peak, int(high_water.split()[1]) * 1024)
result = {
    "kind": "startup plus three HTTP-mocked notifications; not a CPU-duration benchmark",
    "idlestop_version": __version__,
    "cli_command_count": len(app.registered_commands),
    "platform": sys.platform,
    "python": sys.version,
    "peak_rss_bytes": peak,
    "limit_bytes": 60_000_000,
    "rss_budget_pass": peak < 60_000_000,
    "notification_statuses": statuses,
    "transport": "mocked transport; ordinary HTTPX client/TLS construction retained",
}
# Printed JSON is the artifact; redirect stdout to retain a local measurement.
print(json.dumps(result, indent=2))
assert result["rss_budget_pass"], "Configured notification RSS exceeds 60 MB"
