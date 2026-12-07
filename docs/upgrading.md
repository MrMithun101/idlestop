# Upgrades, backups and interrupted-run recovery

The backup/restore examples support the current schema history. Torn-tail repair and outbox serialization described below are changes in **unpublished 0.1.2.dev11**; published 0.1.1 does not contain those repairs. No package upload is part of Phase 11.

Back up **before the first command from a new version opens your state**. Monitor, report, status and control commands can open/migrate SQLite; the separate exporter is read-only. Package versions and database schema versions are different: published 0.1.0 and 0.1.1 both use schema 6, as does unpublished 0.1.2.dev11. Older schemas 1–5 migrate transactionally on open. A database with a higher schema version is refused; do not edit its version rows to bypass that check.

Keep the previous environment or exact wheel and its hash. The [release guide](releasing.md) covers stable TestPyPI artifacts; development versions need their exact checkout/wheel and are not available from the index. An in-place package downgrade is not a database downgrade. Returning to old code also returns its known limitations and bugs.

## Quiesce the home

Use the account that owns the state. Stop startup wrappers, user services or other supervisors that could relaunch monitoring; stop the separate exporter and any report/control clients. Run `idlestop stop --home /absolute/state/home` from the currently installed version and verify that monitor has exited. This stops monitoring, not the machine. A crash can leave a pidfile; **do not signal a PID from an old file or delete an active lock**. The CLI checks process identity and lock ownership. One enforcing monitor per target remains required.

Record `idlestop --version`, the installed wheel/checkout and your state path. Preserve the original config privately. Config can enable enforcement and contain executable hooks; reviewing it is part of an upgrade. Do not run `init` over the retained home. Keep backups on storage you have verified, with sufficient free space and working local SQLite/file locks. SQLite WAL is not supported across network filesystems; a provider's persistent mount must be checked rather than assumed compatible.

## Take a consistent snapshot

Set `IDLESTOP_HOME` to the existing absolute state path and `IDLESTOP_BACKUP` to a **new, absent** private directory outside that home. Run the following Python with the old environment. It uses SQLite's backup API, includes committed WAL data, and never imports idlestop or performs a migration. Stop writers first so config/current-log copies share the intended operational boundary. A backup taken while writers run is only a database snapshot, not an atomic snapshot of all home files.

```python
# idlestop-snapshot
import hashlib
import json
import os
import shutil
import sqlite3
import time
from contextlib import closing
from importlib.metadata import version
from pathlib import Path

home = Path(os.environ["IDLESTOP_HOME"]).expanduser().resolve(strict=True)
backup = Path(os.environ["IDLESTOP_BACKUP"]).expanduser().resolve()
if backup == home or home in backup.parents:
    raise SystemExit("Choose a new backup directory outside the state home.")
if not (home / "idlestop.db").is_file():
    raise SystemExit("No existing database; nothing was created.")
backup.mkdir(mode=0o700)  # Refuse to overwrite a previous backup.
os.umask(0o077)
started = time.monotonic()
def progress(status, remaining, total):
    if time.monotonic() - started > 30:
        raise TimeoutError("Backup exceeded 30 seconds; no completed manifest was written.")
with closing(sqlite3.connect((home / "idlestop.db").as_uri() + "?mode=ro",
                            uri=True, timeout=3)) as source:
    schema = source.execute("SELECT MAX(version) FROM schema_version").fetchone()[0]
    with closing(sqlite3.connect(backup / "idlestop.db")) as target:
        source.backup(target, pages=128, progress=progress, sleep=0.05)
        if target.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise SystemExit("Snapshot integrity check failed; do not restore it.")
for name in ("config.yaml", "events.jsonl"):
    if (home / name).is_file():
        shutil.copyfile(home / name, backup / name)
files = {}
for path in backup.iterdir():
    path.chmod(0o600)
    files[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
manifest = {"format": 1, "package_version": version("idlestop"),
            "schema_version": schema, "files": files}
(backup / "backup.json").write_text(json.dumps(manifest, indent=2) + "\n")
(backup / "backup.json").chmod(0o600)
print("Snapshot complete; keep its directory and previous environment private.")
```

`backup.json` is written last. An interrupted/failed snapshot without it is incomplete; leave it for inspection and retry into another new directory. This example bounds backup progress checks, not every filesystem call. Checksums detect accidental changes, not tampering by someone who can rewrite the manifest. The current JSONL file is included; archived/rotated logs and external checkpoints need their own backups. No credentials, environment variables, pidfiles, lock files or SDK cache directories are copied. Config and logs can still contain private evidence; do not share the backup.

Do not copy just a live `idlestop.db` with `cp`: committed transactions may still reside in its WAL. Do not delete `-wal`/`-shm`, force checkpointing on another writer, or use `immutable=1` to inspect an active database. The backup API supplies a standalone database snapshot; copying that **closed snapshot** during restoration is different from copying the live database.

## Verify the upgrade in a separate home

Install the candidate in a separate virtual environment. For Phase 11, build/install the local unpublished `0.1.2.dev11` wheel; this phase does not upload it. Set `IDLESTOP_BACKUP` to the completed backup and `IDLESTOP_RESTORE` to a **new, absent** home. Run this block in the candidate environment. It verifies checksums and database integrity before creating the home, copies no pidfile/lock, and generates config with enforcement and dry-run notifications off, provider `none`, metadata detection off and action mode `stop`. The original config stays in the backup for comparison.

```python
# idlestop-restore
import hashlib
import json
import os
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

import yaml
from idlestop.config import Config

backup = Path(os.environ["IDLESTOP_BACKUP"]).expanduser().resolve(strict=True)
restore = Path(os.environ["IDLESTOP_RESTORE"]).expanduser().resolve()
manifest = json.loads((backup / "backup.json").read_text())
files = manifest["files"]
if (manifest["format"] != 1 or not isinstance(files, dict)
        or "idlestop.db" not in files
        or not set(files) <= {"idlestop.db", "config.yaml", "events.jsonl"}):
    raise SystemExit("Unsupported snapshot manifest; current state unchanged.")
for name, expected in files.items():
    if hashlib.sha256((backup / name).read_bytes()).hexdigest() != expected:
        raise SystemExit("Snapshot checksum mismatch; current state unchanged.")
with closing(sqlite3.connect((backup / "idlestop.db").as_uri() + "?mode=ro",
                            uri=True, timeout=3)) as connection:
    if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        raise SystemExit("Snapshot integrity check failed; current state unchanged.")
    schema = connection.execute("SELECT MAX(version) FROM schema_version").fetchone()[0]
    if schema != manifest["schema_version"]:
        raise SystemExit("Snapshot schema mismatch; current state unchanged.")
try:
    raw = yaml.safe_load((backup / "config.yaml").read_text()) if "config.yaml" in files else {}
    if not isinstance(raw, dict):
        raise ValueError("config must be a mapping")
    raw.update(enforce=False, provider="none")
    raw.setdefault("notify", {})["notify_in_dry_run"] = False
    raw.setdefault("providers", {})["allow_metadata_detection"] = False
    raw.setdefault("action", {})["mode"] = "stop"
    clean = Config.model_validate(raw)
except (ValueError, TypeError, yaml.YAMLError):
    raise SystemExit("Snapshot config invalid; values omitted; current state unchanged.")
restore.mkdir(mode=0o700)  # Refuse to replace any existing home.
os.umask(0o077)
for name in files:
    if name != "config.yaml":
        shutil.copyfile(backup / name, restore / name)
        (restore / name).chmod(0o600)
(restore / "config.yaml").write_text(yaml.safe_dump(clean.model_dump(mode="json")))
(restore / "config.yaml").chmod(0o600)
print("Restored into a new home with provider actions and dry-run notifications disabled.")
```

Inspect the new home's config without exposing its contents. Run `idlestop report --all --json --home /absolute/new/home` to perform any supported migration and compare history, historical rates, estimates, findings and attribution. Missing earlier prices or counters must stay unknown/zero; an upgrade does not fabricate them. Run `idlestop start --foreground --mock active_training --home /absolute/new/home` and stop it with Ctrl-C to check startup/shutdown offline. `demo` always stays offline too. `doctor` or `test-stop` against the original config may contact configured services; `test-stop` runs the real hook, so they are not part of this offline restoration check.

Only after comparing results should you upgrade the original home, while its writers remain stopped. Inspect/review config, confirm provider inventory and persistence using the existing [manual acceptance checklists](manual-runpod-check.md), and deliberately choose when to restart monitoring. A dry-run pass does not enable or validate enforcement.

## Roll back without overwriting evidence

Stop the candidate's monitor/exporter and supervisors. Keep the candidate home intact for investigation. Reuse the matching previous environment/wheel, restore the **pre-upgrade snapshot into another new home** with the block above, and repeat the report/offline checks there. A code rollback must use a schema that that old version supports. Never point an incompatible older version at the upgraded database or manually delete migration/version rows. There is no automatic reverse migration or merge of post-backup history.

The restored home starts at the snapshot: later observations, acknowledged controls and counter increments are absent. Its metric counters can therefore go backward; Prometheus must treat this as a counter reset. Snapshot pauses/queued controls return too. Startup drains queued controls, marks pending notifications interrupted and pending stop dispatches delivery unknown, and reapplies grace/fresh qualification. It does not replay those external claims or establish whether a provider action actually happened. Reconcile uncertain actions in the provider console before any fresh enforcement.

## Crash boundaries and verification

A normal SIGTERM/SIGINT flushes observed partial aggregates and releases the pidfile. SIGKILL cannot run cleanup: pending samples/attribution may be lost, the running flag can look fresh until heartbeat expiry, and a stale pidfile can remain. On restart, completed idle periods end at their last persisted observation, excluding downtime. No pre-crash warning/hook/countdown is resumed. Accepted-request savings remain capped estimates; restart is an observation, not proof that billing stopped.

SQLite is the retained event source. JSONL is an at-least-once mirror: an interrupted append can leave a partial line, while a crash after fsync but before the database acknowledgement can duplicate a complete line. Current writers preserve a torn tail and separate replayed records with a newline; `logs` skips incomplete lines and tolerates invalid UTF-8. Concurrent current writers serialize their outbox batches. This does not coordinate an older writer or arbitrary external tools, reconstruct missing file fragments, or promise globally unique event IDs after retention or database restoration.

From a development checkout, run the recovery checks without GPU/cloud credentials:

```sh
PYTHONPATH=src python -m pytest tests/unit/test_event_recovery.py tests/unit/test_storage_upgrades.py tests/integration/test_crash_recovery.py tests/integration/test_backup_guide.py -q
```

Tests freeze schemas 1–6 from the published 0.1.0 source, inject migration errors, kill real children during migration and after file fsync, restart an abruptly killed offline daemon, and execute these exact snapshot/restore blocks with committed WAL data. They verify process failures on the test filesystem, not power-loss durability, remote mount semantics, corruption repair or hardware fault tolerance. Disk-full/fsync failures leave pending events unacknowledged; there is no guarantee of continued monitoring when durable local I/O fails.

Official sources checked 2026-12-07: [SQLite backup API](https://www.sqlite.org/backup.html), [Python 3.9 Connection.backup](https://docs.python.org/3.9/library/sqlite3.html#sqlite3.Connection.backup), [WAL persistence and filesystem constraints](https://www.sqlite.org/wal.html), [SQLite transactions](https://www.sqlite.org/lang_transaction.html).
