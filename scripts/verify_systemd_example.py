"""Validate an adapted user unit and real mock foreground lifecycle, without installing it."""

from __future__ import annotations

import configparser
import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def main() -> None:
    analyzer = shutil.which("systemd-analyze")
    executable = shutil.which("idlestop")
    assert analyzer and executable, "Install idlestop and run on Linux with systemd-analyze"
    assert os.getuid() != 0, "Run as an ordinary user"
    version = subprocess.check_output([analyzer, "--version"], text=True).splitlines()[0]
    root = Path(__file__).resolve().parent.parent
    with tempfile.TemporaryDirectory(prefix="idlestop-unit-") as directory:
        temporary = Path(directory)
        home = temporary / "state"
        home.mkdir(mode=0o700)
        config = home / "config.yaml"
        config.write_text("provider: none\nenforce: false\ndetection:\n  sample_interval: 0.2s\n")
        runtime = temporary / "runtime"
        runtime.mkdir(mode=0o700)
        env = {**os.environ, "XDG_RUNTIME_DIR": str(runtime)}
        unit = (root / "docs/systemd/idlestop.service").read_text()
        unit = unit.replace("%h/.local/share/idlestop/venv/bin/python", sys.executable)
        unit = unit.replace("%h/.local/share/idlestop/venv/bin/idlestop", executable)
        unit = unit.replace("%h/.local/state/idlestop", str(home))
        adapted = temporary / "idlestop.service"
        adapted.write_text(unit)
        checked = subprocess.run(
            [analyzer, "--user", "--man=no", "verify", str(adapted)],
            env=env,
            capture_output=True,
            text=True,
        )
        assert checked.returncode == 0, checked.stdout + checked.stderr
        parser = configparser.ConfigParser(interpolation=None)
        parser.read_string(unit)
        guard = shlex.split(parser["Service"]["ExecStartPre"])
        command = shlex.split(parser["Service"]["ExecStart"]) + ["--mock", "active_training"]
        states = []
        for _ in range(2):
            subprocess.run(guard, check=True, capture_output=True, text=True)
            with (temporary / "output.log").open("w") as output:
                child = subprocess.Popen(command, stdout=output, stderr=output)
                try:
                    deadline = time.monotonic() + 10
                    while time.monotonic() < deadline:
                        if child.poll() is not None:
                            raise AssertionError((temporary / "output.log").read_text())
                        result = subprocess.run(
                            [executable, "status", "--json", "--home", str(home)],
                            capture_output=True,
                            text=True,
                            timeout=5,
                        )
                        if result.returncode == 0:
                            status = json.loads(result.stdout)
                            states.append(status)
                            break
                        time.sleep(0.05)
                    else:
                        raise AssertionError("mock foreground unit command never became ready")
                finally:
                    if child.poll() is None:
                        child.send_signal(signal.SIGTERM)
                    child.wait(timeout=10)
                assert child.returncode == 0
                assert not (home / "idlestop.pid").exists()
        assert all(s["mode"] == "DRY RUN" and s["state"] == "ACTIVE" for s in states)
        # Network warm-up can be the first status reason; do not weaken it
        # or wait a real minute just to see the lower-priority grace reason.
        events = [json.loads(line) for line in (home / "events.jsonl").read_text().splitlines()]
        grace_starts = [event for event in events if "startup grace reapplied" in event["reason"]]
        assert len(grace_starts) == 2
        assert all(s["idle_minutes"] == 0 for s in states)
        baseline = config.read_text()
        for rejected in [
            baseline.replace("enforce: false", "enforce: true"),
            baseline + "action:\n  mode: terminate\n",
        ]:
            config.write_text(rejected)
            refused = subprocess.run(guard, capture_output=True, text=True)
            assert refused.returncode != 0 and "dry-run" in refused.stderr
            assert config.read_text() == rejected
            assert not (home / "idlestop.pid").exists()
        invalid = baseline + "price_per_hour: SYNTHETIC_PRIVATE_VALUE\n"
        config.write_text(invalid)
        refused = subprocess.run(guard, capture_output=True, text=True)
        assert refused.returncode != 0
        assert "Cannot validate example config" in refused.stderr
        assert "SYNTHETIC_PRIVATE_VALUE" not in refused.stderr + refused.stdout
        user_bus = subprocess.run(
            ["systemctl", "--user", "show-environment"], capture_output=True, timeout=5
        )
        print(
            json.dumps(
                {
                    "systemd_version": version,
                    "syntax": "user-scope verify passed with adapted paths",
                    "foreground_mock_runs": len(states),
                    "startup_grace_reapplied_events": len(grace_starts),
                    "initial_idle_minutes": [s["idle_minutes"] for s in states],
                    "sigterm_cleanup": True,
                    "enforcing_config_refused": True,
                    "terminate_mode_refused": True,
                    "invalid_config_values_not_logged": True,
                    "user_bus_available": user_bus.returncode == 0,
                    "service_installed_or_enabled": False,
                    "provider_called": False,
                },
                indent=2,
            )
        )


if __name__ == "__main__":
    main()
