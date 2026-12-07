"""Real append/rotate/append and CLI follower behavior in a disposable user-owned home."""

from __future__ import annotations

import argparse
import json
import os
import selectors
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from idlestop.storage import Storage


def wait_text(stream, expected, output):
    with selectors.DefaultSelector() as selector:
        selector.register(stream, selectors.EVENT_READ)
        deadline = time.monotonic() + 10
        while expected not in output:
            assert time.monotonic() < deadline, f"Follower did not emit {expected!r}"
            for key, _ in selector.select(timeout=0.1):
                data = os.read(key.fileobj.fileno(), 4096)
                assert data, "Follower exited unexpectedly"
                output.extend(data)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-logrotate", action="store_true")
    args = parser.parse_args()
    logrotate = shutil.which("logrotate")
    assert logrotate or not args.require_logrotate, "Install logrotate for this acceptance"
    assert os.getuid() != 0, "Use an ordinary account"
    root = Path(__file__).resolve().parent.parent
    with tempfile.TemporaryDirectory(prefix="idlestop-rotation-") as directory:
        home = Path(directory) / "home"
        database = Storage(home)
        path = home / "events.jsonl"
        (home / "config.yaml").write_text("enforce: false\nprovider: none\n")
        marker = home / "idlestop.pid"
        marker.write_text("synthetic marker, not a real daemon pidfile")
        inode = (home / "idlestop.db").stat().st_ino
        database.record_message(1, "ACTIVE", "BEFORE_ROTATION")
        child = subprocess.Popen(
            [sys.executable, "-u", "-m", "idlestop", "logs", "--follow", "--home", str(home)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        output = bytearray()
        try:
            assert child.stdout is not None
            wait_text(child.stdout, b"BEFORE_ROTATION", output)
            with path.open("a") as old_writer:
                if logrotate:
                    template = (root / "docs/logrotate.conf.example").read_text()
                    config = home / "logrotate.conf"
                    config.write_text(template.replace("@IDLESTOP_HOME@", str(home)))
                    subprocess.run(
                        [
                            logrotate,
                            "--force",
                            "--state",
                            str(home / "rotation.state"),
                            str(config),
                        ],
                        check=True,
                        capture_output=True,
                        text=True,
                    )
                else:
                    path.rename(home / "events.jsonl.1")
                    os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
                archive = home / "events.jsonl.1"
                database.record_message(2, "ACTIVE", "AFTER_ROTATION")
                # A writer already holding the old descriptor can finish there.
                old_writer.write(
                    json.dumps(
                        {
                            "ts": 3,
                            "from_state": "ACTIVE",
                            "to_state": "ACTIVE",
                            "reason": "OLD_DESCRIPTOR_MARKER",
                        }
                    )
                    + "\n"
                )
                old_writer.flush()
                wait_text(child.stdout, b"OLD_DESCRIPTOR_MARKER", output)
            assert b"AFTER_ROTATION" not in output
            assert "BEFORE_ROTATION" in archive.read_text()
            assert "OLD_DESCRIPTOR_MARKER" in archive.read_text()
            assert (
                "AFTER_ROTATION" in path.read_text() and "BEFORE_ROTATION" not in path.read_text()
            )
            assert stat.S_IMODE(path.stat().st_mode) == 0o600
            assert (home / "idlestop.db").stat().st_ino == inode
            assert (home / "config.yaml").read_text() == "enforce: false\nprovider: none\n"
            assert marker.read_text() == "synthetic marker, not a real daemon pidfile"
            result = subprocess.run(
                [sys.executable, "-m", "idlestop", "logs", "--home", str(home)],
                check=True,
                capture_output=True,
                text=True,
                timeout=10,
            )
            assert "AFTER_ROTATION" in result.stdout and "BEFORE_ROTATION" not in result.stdout
            assert database.connection.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 2
            version = (
                subprocess.check_output([logrotate, "--version"], text=True).splitlines()[0]
                if logrotate
                else "manual rename/exclusive create"
            )
            print(
                json.dumps(
                    {
                        "rotator": version,
                        "append_rotate_append": "passed",
                        "active_mode": "0600",
                        "follower_stays_on_old_descriptor": True,
                        "new_reader_sees_new_file": True,
                        "in_flight_old_writer_preserved": True,
                        "database_inode_config_pid_unchanged": True,
                        "external_network_or_provider": False,
                    },
                    indent=2,
                )
            )
        finally:
            if child.poll() is None:
                child.send_signal(signal.SIGINT)
            child.wait(timeout=5)
            database.close()


if __name__ == "__main__":
    main()
