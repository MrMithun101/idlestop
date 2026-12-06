"""Real child-process lifecycle. No GPU, provider account, root, or systemd."""

import json
import os
import signal
import subprocess
import sys
import time

import pytest

from idlestop.daemon import running_pid


def cli(home, *args):
    return subprocess.run(
        [sys.executable, "-m", "idlestop", *args, "--home", str(home)],
        capture_output=True,
        text=True,
        timeout=20,
    )


def wait_ack(home, expected, timeout=5):
    import sqlite3

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with sqlite3.connect(home / "idlestop.db") as db:
            result = db.execute("SELECT pause_until FROM control_state WHERE id=1").fetchone()[0]
            if bool(result) == expected:
                return
        time.sleep(0.05)
    pytest.fail("control request not acknowledged")


def test_background_status_pause_resume_and_stop(tmp_path):
    (tmp_path / "config.yaml").write_text("detection:\n  sample_interval: 0.2s\n")
    started = cli(tmp_path, "start", "--mock", "active_training")
    try:
        assert started.returncode == 0, started.stdout + started.stderr
        assert "DRY RUN" in started.stdout
        pid = running_pid(tmp_path)
        assert pid is not None
        second = cli(tmp_path, "start", "--mock", "active_training")
        assert second.returncode == 2 and "already running" in second.stdout
        result = cli(tmp_path, "status", "--json")
        payload = json.loads(result.stdout)
        assert result.returncode == 0 and payload["mode"] == "DRY RUN"
        assert cli(tmp_path, "pause", "2h").returncode == 0
        wait_ack(tmp_path, True)
        assert cli(tmp_path, "resume").returncode == 0
        wait_ack(tmp_path, False)
        result = cli(tmp_path, "stop")
        assert result.returncode == 0, result.stdout + result.stderr
        assert not (tmp_path / "idlestop.pid").exists()
        assert cli(tmp_path, "status").returncode == 1
    finally:
        pid = running_pid(tmp_path)
        if pid is not None:
            os.kill(pid, signal.SIGTERM)


@pytest.mark.parametrize("signum", [signal.SIGTERM, signal.SIGINT])
def test_foreground_signals_remove_pidfile_and_flush(tmp_path, signum):
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "idlestop",
            "start",
            "--foreground",
            "--mock",
            "active_training",
            "--home",
            str(tmp_path),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        deadline = time.monotonic() + 10
        while not (tmp_path / "events.jsonl").exists() and time.monotonic() < deadline:
            if process.poll() is not None:
                pytest.fail(str(process.communicate()))
            time.sleep(0.05)
        assert running_pid(tmp_path) == process.pid
        process.send_signal(signum)
        stdout, stderr = process.communicate(timeout=5)
        assert process.returncode == 0, stdout + stderr
        assert not (tmp_path / "idlestop.pid").exists()
        assert "machine unchanged" in (tmp_path / "events.jsonl").read_text()
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=5)
