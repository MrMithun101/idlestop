"""Execute the exact operator snapshot/restore blocks against temporary WAL homes."""

import json
import os
import re
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest
import yaml

from idlestop.clock import FakeClock
from idlestop.config import load_config
from idlestop.daemon import Daemon
from idlestop.reporting import build_report
from idlestop.storage import Storage

GUIDE = Path(__file__).resolve().parents[2] / "docs/upgrading.md"


def block(kind, home, backup, restore):
    source = re.search(r"```python\n# idlestop-" + kind + r"\n(.*?)\n```", GUIDE.read_text(), re.S)[
        1
    ]
    return subprocess.run(
        [sys.executable, "-c", source],
        env={
            **os.environ,
            "IDLESTOP_HOME": str(home),
            "IDLESTOP_BACKUP": str(backup),
            "IDLESTOP_RESTORE": str(restore),
        },
        capture_output=True,
        text=True,
        timeout=40,
    )


def snapshot(home, backup, restore):
    result = block("snapshot", home, backup, restore)
    assert result.returncode == 0, result.stdout + result.stderr


def restore(home, backup, target):
    result = block("restore", home, backup, target)
    assert result.returncode == 0, result.stdout + result.stderr


def test_snapshot_includes_wal_and_restore_preserves_history_but_disables_actions(tmp_path):
    home, backup, target = (tmp_path / n for n in ("original", "backup", "restored"))
    db = Storage(home)
    # Keep this WAL connection open throughout the backup: raw live-file copying
    # would not be a reliable way to capture these newly committed rows.
    with db.connection:
        db.connection.execute(
            "INSERT INTO idle_periods(start,end,duration,outcome,price_per_hour,observed_until) "
            "VALUES(100,1900,1800,'dry-run','2',1900)"
        )
        db.connection.execute(
            "UPDATE metric_counters SET epoch=100,idle_seconds='1800',"
            "priced_waste_dollars='1',stops=2"
        )
    db.request("pause", 1900, 7200)
    db.record_message(1900, "ACTIVE", "private historical event")
    raw_config = {
        "enforce": True,
        "provider": "runpod",
        "price_per_hour": 2,
        "action": {"mode": "terminate", "pre_stop_hook": "exit 37"},
        "notify": {"ntfy_topic_env": "PHASE11_MUST_NOT_SEND"},
        "providers": {"allow_metadata_detection": True},
    }
    config_bytes = yaml.safe_dump(raw_config).encode()
    (home / "config.yaml").write_bytes(config_bytes)
    assert (home / "idlestop.db-wal").stat().st_size > 0
    before = list(db.connection.iterdump())
    snapshot(home, backup, target)
    assert list(db.connection.iterdump()) == before
    assert (home / "config.yaml").read_bytes() == config_bytes
    manifest = json.loads((backup / "backup.json").read_text())
    assert manifest["schema_version"] == 6
    assert set(manifest["files"]) == {"idlestop.db", "config.yaml", "events.jsonl"}
    assert backup.stat().st_mode & 0o777 == 0o700
    assert all(p.stat().st_mode & 0o777 == 0o600 for p in backup.iterdir())
    restore(home, backup, target)
    assert not (target / "idlestop.pid").exists() and not (target / "daemon.lock").exists()
    assert target.stat().st_mode & 0o777 == 0o700
    assert all(p.stat().st_mode & 0o777 == 0o600 for p in target.iterdir())
    config = load_config(target)
    assert not config.enforce and config.provider == "none" and config.action.mode == "stop"
    assert not config.notify.notify_in_dry_run and not config.providers.allow_metadata_detection
    restored = Storage(target)
    assert build_report(restored, "all", 3000)["estimated_waste_dollars"] == "1.00"
    assert restored.metric_totals() == db.metric_totals()
    assert (
        restored.connection.execute("SELECT acknowledged FROM control_requests").fetchone()[0]
        is None
    )
    restored.close()
    Daemon(target, config, FakeClock(), mock="active_training").run(
        max_samples=2, use_signals=False
    )
    assert list(db.connection.iterdump()) == before  # Original home stayed untouched.
    db.close()


@pytest.mark.parametrize("version", range(1, 7))
def test_documented_snapshot_does_not_migrate_but_candidate_open_does(legacy_database, version):
    home = legacy_database(version)
    backup, target = home.parent / "backup", home.parent / "candidate"
    snapshot(home, backup, target)
    with closing(sqlite3.connect(home / "idlestop.db")) as connection:
        assert (
            connection.execute("SELECT MAX(version) FROM schema_version").fetchone()[0] == version
        )
    restore(home, backup, target)
    with closing(sqlite3.connect(target / "idlestop.db")) as connection:
        assert (
            connection.execute("SELECT MAX(version) FROM schema_version").fetchone()[0] == version
        )
    db = Storage(target)
    assert db.connection.execute("SELECT MAX(version) FROM schema_version").fetchone()[0] == 6
    assert db.connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    db.close()


@pytest.mark.parametrize("failure", ["checksum", "unsafe_name", "existing_home"])
def test_restore_refuses_bad_input_and_never_overwrites_current_home(tmp_path, failure):
    home, backup, target = (tmp_path / n for n in ("original", "backup", "restored"))
    db = Storage(home)
    db.close()
    snapshot(home, backup, target)
    if failure == "checksum":
        with (backup / "idlestop.db").open("ab") as stream:
            stream.write(b"changed")
    elif failure == "unsafe_name":
        p = backup / "backup.json"
        manifest = json.loads(p.read_text())
        manifest["files"]["../other.db"] = "0" * 64
        p.write_text(json.dumps(manifest))
    else:
        target.mkdir()
        (target / "keep").write_text("unchanged")
    result = block("restore", home, backup, target)
    assert result.returncode != 0
    if failure == "existing_home":
        assert (target / "keep").read_text() == "unchanged"
        assert not (target / "idlestop.db").exists()
    else:
        assert not target.exists()
    assert (home / "idlestop.db").exists()


@pytest.mark.parametrize("failure", ["no_database", "existing_backup"])
def test_snapshot_refuses_missing_database_and_existing_backup(tmp_path, failure):
    home, backup, target = (tmp_path / n for n in ("original", "backup", "restored"))
    home.mkdir()
    if failure == "existing_backup":
        db = Storage(home)
        db.close()
        backup.mkdir()
        (backup / "keep").write_text("unchanged")
    result = block("snapshot", home, backup, target)
    assert result.returncode != 0
    if failure == "no_database":
        assert not backup.exists() and not (home / "idlestop.db").exists()
    else:
        assert (backup / "keep").read_text() == "unchanged"
