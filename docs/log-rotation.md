# User-operated JSONL event rotation

`storage.retention_days` cleans retained SQLite history; it does **not** rotate `$IDLESTOP_HOME/events.jsonl`. Inspect file sizes and choose an archive/removal policy appropriate to your disk. At an illustrative 500 bytes/event, 100,000 records take about 50 MB before filesystem overhead; actual event sizes and frequency vary. There is no default event-rate or disk-use guarantee.

The current writer opens the JSONL path for each mirrored batch, flushes/fsyncs, closes it, then marks database events mirrored. A later batch opens the current path again. This supports **rename/create** rotation. A writer already holding the previous descriptor can finish in the renamed archive. Retain that archive; do not immediately delete or compress it while a batch may still be writing.

The current `idlestop logs --follow` opens the path once and follows that descriptor. It does **not** detect rename or follow the new file by name. After rotation, press Ctrl-C and start `idlestop logs --follow` again. Restarting the reader does not restart monitoring or stop the machine. New `logs` invocations read only the current file; inspect old archives separately when needed. Missing lines from the active view do not prove missing database events.

## Optional logrotate example

If logrotate is already available on the machine, adapt [logrotate.conf.example](logrotate.conf.example) by replacing `@IDLESTOP_HOME@` with your absolute, user-owned state directory. Put the edited config in your own directory, for example `~/.config/idlestop/logrotate.conf`. Do not use `~` or environment variables in the config path itself. Only the exact `events.jsonl` file is selected; no wildcard includes database/config files.

Run as the account that owns the state home:

```sh
mkdir -p "$HOME/.local/state/idlestop-rotation"
logrotate --debug --state "$HOME/.local/state/idlestop-rotation/status" "$HOME/.config/idlestop/logrotate.conf"
logrotate --state "$HOME/.local/state/idlestop-rotation/status" "$HOME/.config/idlestop/logrotate.conf"
```

The debug command reports planned work without rotating. The ordinary command rotates only when its size condition is met. `--force` overrides that condition; use it only when you intentionally want an immediate rotation. No cron, timer, sudo, new runtime dependency or automatic cleanup is installed by idlestop.

The example uses a 10 MB trigger, creates the new file with mode **0600**, keeps archives indefinitely (`rotate -1`), and avoids compression. **You must inspect, archive and eventually remove old files yourself**; this example bounds neither total archive size nor retention. Do not let multiple tools rotate the same path. Leave archives writable until any in-flight append has finished.

`copytruncate` is deliberately excluded: copying and then truncating a live writer has a loss window. Rename/create preserves the old inode for open readers/writers and sends the next open to the new file. Compression can be added only after verifying all old writers have closed; `delaycompress` postpones work but is not proof that a descriptor has closed.

Do not delete, replace, rotate or copy-truncate the active `idlestop.db`, `-wal`, `-shm`, pidfile, lock, controls or config as part of JSONL rotation. SQLite's live files have different coordination requirements. This example does not change enforcement, qualification history or database retention. Archives can still contain event/hook evidence; keep permissions private and review contents before sharing.

## Verify the boundary without real resources

From a checkout with idlestop installed:

```sh
python scripts/verify_log_rotation.py
```

The script uses a disposable user-owned home, real Storage appends and a real CLI follower. It rotates using installed logrotate, or manual rename/exclusive create when unavailable. It demonstrates an old in-flight writer finishing in the archive, the old follower staying there, and a restarted reader seeing the new event. It checks mode 0600, retained database events, and untouched database inode/config/pid markers. No monitor, provider or external network is involved. CI requires the real logrotate path with `--require-logrotate`.

Official reference checked 2026-12-06: [logrotate manual](https://github.com/logrotate/logrotate/blob/main/logrotate.8.in), including `create`, `rotate`, `nocompress`, `copytruncate`, debug/state and delayed compression behavior. Writer/follower behavior is verified against this repository's `Storage.mirror_events` and CLI `logs`; no follower reopen behavior is assumed.

## Interrupted appends

Beta 0.1.2b1 includes the Phase 11 repair that serializes cooperating outbox writers and separates a replayed event from an unterminated tail with a newline, preserving the original bytes. The log reader skips incomplete lines and tolerates invalid UTF-8. A crash between fsync and the database acknowledgement can still duplicate a complete event; the mirror is at least once. These repairs are not in published 0.1.1. See [recovery and backup boundaries](upgrading.md); rotation does not reconstruct damaged records or back up SQLite.
