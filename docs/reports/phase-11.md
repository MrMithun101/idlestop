# Phase 11 report — upgrade and recovery verification

Date: 2026-12-07. **Complete. All 675 local tests and all eight final Linux CI jobs pass.** Mithun approved upgrade/recovery verification and confirmed fixes in unpublished **0.1.2.dev11**. [D-073](../../DECISIONS.md#d-073-phase-11-verifies-upgrades-and-interrupted-run-recovery) records the scope. No package upload or live cloud action is included. Phase 12 has not started.

## What was built

- Repaired a reproduced event-recovery failure: a committed pending event appended after an unterminated JSONL fragment was joined to that fragment and then marked mirrored despite being unreadable. Current writers preserve the old bytes and separate replayed records with a newline.
- Serialized cooperating outbox writers before selecting pending rows, preventing the reproduced concurrent double append. Flush/fsync still precedes acknowledgement; failed fsync leaves pending rows for replay. The log reader tolerates invalid UTF-8 and retains its categorical incomplete-line message.
- Thirty-nine new recovery checks: frozen schema inputs, historical evidence/controls/prices/counters, migration errors and real SIGKILL boundaries, abruptly killed offline daemon recovery, and exact operator snapshot/restore commands against committed WAL data.
- [Upgrade/backup/rollback guide](../upgrading.md) with consistent SQLite snapshots, checksums/integrity checks, private permissions and refusal to overwrite an existing backup/home. Restoration uses a new home with enforcement, provider selection/metadata detection and dry-run notifications disabled. The current home and prior environment remain available.
- Unpublished development version and linked operations/safety/log-rotation guidance. SQLite remains **schema 6**. Detection/enforcement thresholds, pricing, provider permissions and notification retry rules are unchanged.

## Files added or changed

| Files | Purpose |
| --- | --- |
| `src/idlestop/{storage,cli}.py` | Serialized, boundary-preserving event replay and tolerant log reading |
| `src/idlestop/__init__.py`, `pyproject.toml`, `CHANGELOG.md` | Unpublished 0.1.2.dev11 and recorded repairs |
| `tests/unit/test_event_recovery.py` | Six torn-tail, invalid-byte, fsync and concurrent-writer cases |
| `tests/fixtures/storage/history.json`, `tests/conftest.py`, `tests/unit/test_storage_upgrades.py` | Frozen historical schemas and thirteen preservation/transaction/future-version checks |
| `tests/integration/test_crash_recovery.py` | Eight real process-kill and restart cases |
| `tests/integration/test_backup_guide.py`, `tests/integration/Dockerfile` | Twelve exact-guide snapshot/restore cases; guide available in the rootless test image |
| `docs/upgrading.md`, `README.md`, `docs/{usage,safety,log-rotation}.md` | Operational upgrade, backup, rollback and crash limits |
| `DECISIONS.md`, Phase 10 approval, this report and Phase 11 evidence | Authorization, choices and actual verification |

## How to try it

From a checkout with development dependencies installed, build/install the unpublished candidate locally; no index upload is required:

```sh
python -m build
python -m pip install --no-deps --force-reinstall dist/idlestop-0.1.2.dev11-py3-none-any.whl
idlestop --version
idlestop demo forgotten_jupyter --seconds 0 --price 2
PYTHONPATH=src python -m pytest tests/unit/test_event_recovery.py tests/unit/test_storage_upgrades.py tests/integration/test_crash_recovery.py tests/integration/test_backup_guide.py -q
```

Expect `0.1.2.dev11` and **39 recovery tests passing**. These checks use synthetic evidence, local files and disposable child processes. Before a real upgrade, follow [the complete guide](../upgrading.md): stop writers/supervisors, retain the prior environment, snapshot before any new-version state command, validate in a separate home, and keep the original state available. Do not delete WAL files, rewrite schema versions or test a real hook as part of an offline restore.

## Test results

Local Python 3.12.5 full suite:

```text
Required test coverage of 75.0% reached. Total coverage: 92.17%
============================= 675 passed in 56.41s =============================
```

Ruff check/format passes **109 Python files**; strict mypy passes **43 application source files**. Storage coverage is **96%**. Detector/policy coverage is **100%**, cost **99%**. The candidate wheel/source archive build and strict Twine checks pass. The installed local package and source version agree.

### Reproduced failures and recovery boundaries

Running the six event regressions against the original published 0.1.1 source gives **4 failed, 2 passed**: joined ASCII/invalid-byte tails, invalid UTF-8 reading and concurrent duplicate append. All six pass after the repair. The two already-passing cases cover an intact line boundary and an fsync failure leaving its database claim unacknowledged.

Frozen schema statements come from the actual published 0.1.0 source, independently of current migration constants. Schema 1–6 upgrades preserve samples, idle endpoints, controls, historical prices, notification kind/cooldown conversion and existing counters. Earlier prices/counters/findings are not invented. Error injection and real SIGKILL before each migration commit preserve the original logical database and permit a successful retry. Future-schema rejection leaves logical rows/schema unchanged.

A child killed after event fsync but before acknowledgement leaves a pending database row. Restart replays the complete event, intentionally demonstrating the **at-least-once duplicate window**. An abruptly killed idle mock daemon leaves its stale pidfile and last heartbeat; restart safely takes the released lock, closes idle time at its last observation, excludes the gap, reapplies grace and interrupts pending notifications/dispatch claims without external replay or invented savings.

The exact guide commands capture committed WAL rows, preserve the original home, check integrity/hashes, refuse missing inputs or existing destinations, reject changed/unsafe manifests, and restore privately with actions disabled. The guide is copied into the rootless test image because the tests execute its literal code blocks.

### Actual published-wheel upgrade and rollback

Independently downloaded, SHA-256-verified public 0.1.0 and 0.1.1 wheels were extracted into separate temporary import roots. Actual 0.1.0 code created offline daemon history. Opening that home with 0.1.1 and then the candidate preserved **every logical database row and the full report hash**, including 13 diagnosis windows, one idle period and one pending control. Each stage retained schema 6, integrity `ok`, 990 idle seconds, **$0.55 estimated waste**, $0.00 saved and identical persistent counters. Socket connections were blocked during those stages.

A separate complete rollback used the actual 0.1.1 environment to snapshot, ran the candidate to add post-snapshot observations/acknowledgements, then restored the snapshot into a new home using 0.1.1. Restored rows/reports matched the snapshot; candidate changes stayed intact in the original temporary home. Configured provider `none` and absent notification channels kept the candidate offline; the old-version report also blocked socket connects. This checks the documented same-schema rollback, not an automatic reverse migration.

### Linux CI and resources

All eight [final CI jobs passed](https://github.com/MrMithun101/idlestop/actions/runs/47866784453) at `fa5cd77ff6ab5b602a815e96250ca4775e929c21`: Python 3.9–3.12, quality, operator examples, fresh installed-wheel acceptance and the complete rootless-container checks. Every matrix version passed 675 tests, with Linux coverage from 93.44% to 93.55%. Fresh-wheel acceptance as UID 10001 verifies the candidate's exact reviewed files and literal quickstarts with synthetic prerequisites. The rootless image executes all recovery cases and existing notification/provider/diagnosis/exporter/attribution RSS smokes, real logrotate and isolated Prometheus/promtool checks.

The [raw local resource record](../benchmarks/phase-11-macos.json) measures the installed candidate for **180.3559 seconds**, using **0.301906 CPU seconds / 0.16739% of one core** and **43,499,520 bytes / 43.5 MB peak RSS**. Both observed budgets pass. Source and installed distribution versions agree; installed wheel files match the final runtime. The host also ran local tests during part of this smoke.

This is one synthetic training GPU, default diagnosis, ten-second samples and real CLI startup/shutdown, with no configured notifications/live providers. The external sampler and optional helpers/exporter are separate. It is **not a thirty-minute qualification**, a worst-case scaling claim or a replacement for the published 0.1.1 release's recorded gate. [Combined evidence](../benchmarks/phase-11.json) records artifact hashes, exact CI, published-wheel comparisons and rollback observations. All **295 local Markdown targets/anchors pass**.

## Decisions made

- [D-073: approved upgrade/recovery scope and unpublished version](../../DECISIONS.md#d-073-phase-11-verifies-upgrades-and-interrupted-run-recovery)
- [D-074: preserve event bytes and separate serialized replay](../../DECISIONS.md#d-074-replay-committed-events-after-an-interrupted-jsonl-append)
- [D-075: frozen upgrade inputs and separate-home restoration](../../DECISIONS.md#d-075-verify-upgrades-and-restore-snapshots-into-a-separate-home)

SQLite behavior and backup choices are grounded in its official [transactions](https://www.sqlite.org/lang_transaction.html), [backup API](https://www.sqlite.org/backup.html), [WAL constraints](https://www.sqlite.org/wal.html), and Python's [Connection.backup](https://docs.python.org/3.9/library/sqlite3.html#sqlite3.Connection.backup) documentation. Process/file boundaries are verified against this implementation; no atomic commit across SQLite and JSONL is claimed.

## Known limitations / open questions

- The repairs exist only in the unpublished development checkout/wheel. Published 0.1.0/0.1.1 packages retain their original code and hashes. No production/TestPyPI upload, tag, publisher change or repository-visibility change occurred.
- SQLite and JSONL cannot commit atomically together. Complete duplicates can occur after crashes; torn fragments remain as evidence. This is not globally unique event delivery across retention/restoration, and older/arbitrary writers do not follow the new serialization.
- The outbox write reservation spans file fsync. Slow/failing local I/O can block other writers up to their existing timeout and stop monitoring. Process-kill and injected I/O tests do not establish power-loss durability, storage hardware guarantees, network-filesystem support or arbitrary-corruption repair.
- Backups need private storage and the prior environment. Checksums do not authenticate an editable manifest. Config/current logs are not atomic with a live database snapshot; quiesce writers, and back up external checkpoints/archived logs separately. Restore cannot merge post-backup history and can reset counters or revive snapshot controls.
- Live GPU/NVML, namespaces, provider permissions/actions/storage, notifications, restart and billing acceptance remain user-run checks. No real provider call, GPU measurement or destructive hook was used here. Reconcile unknown prior cloud actions independently before fresh enforcement.
- Local Docker was not restarted or pruned. GitHub runners provide actual Linux/rootless-container evidence. The short synthetic resource smoke cannot establish worst-case scaling, real NVML overhead or combined helper/exporter memory.

**Phase 11 complete. Stopped before Phase 12.**


## Approval and next scope

Mithun requested RunPod-first live validation and a supervised dry-run beta on 2026-12-07. They chose TestPyPI 0.1.2b1 with bundled docs while retaining private GitHub, and will run the live trial and return sanitized results. [D-076](../../DECISIONS.md#d-076-phase-12-prepares-a-runpod-first-supervised-beta) records that boundary.
