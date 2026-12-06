# Configuration reference — Phase 2

Run `idlestop init` to write defaults to `$IDLESTOP_HOME/config.yaml`. It refuses to overwrite an existing config. All commands accept `--home PATH`, with command-level > global > environment > `~/.idlestop` precedence.

Durations accept positive numeric seconds or strings like `10s`, `30m`, `2h`, `0.5s`. Generated YAML uses numeric seconds. Zero, negative, non-finite, and malformed durations are rejected. Unknown keys, invalid regexes, and invalid ranges produce field-specific errors without echoing values.

```yaml
enforce: false
provider: auto
price_per_hour: null
savings_cap_hours: 12

detection:
  sample_interval: 10s
  gpu_util_threshold: 5
  mem_util_threshold: 5
  idle_window: 30m
  idle_fraction: 0.95
  max_active_burst: 60s
  network_keepalive_mbps: 5
  startup_grace: 20m
  keepalive_processes: []

action:
  cancel_window: 10m
  pre_stop_hook: null
  pre_stop_hook_timeout: 5m
  on_hook_failure: abort
  mode: stop

notify:
  slack_webhook_env: null
  discord_webhook_env: null
  ntfy_topic_env: null
  ntfy_base_url: https://ntfy.sh
  notify_in_dry_run: true
  cooldown: 30m

providers:
  allow_metadata_detection: false
  runpod:
    api_key_env: RUNPOD_API_KEY
  aws: {}
  gcp: {}
  generic:
    stop_command: null

storage:
  retention_days: 30
```

| Group | Phase 2 behavior |
| --- | --- |
| `enforce`, `action.mode` | Enforcement or termination refuses startup in Phase 2 |
| `detection` | Fully used; idle window must be at least the sample interval |
| `provider` | Local RunPod signal or explicit setting selects pricing; no provider/metadata APIs |
| `price_per_hour` | Whole-machine USD/hour; start --price overrides for the run; historical periods snapshot it |
| `savings_cap_hours` | Snapshotted cap for actual-stop savings; no actual stops occur in Phase 2 |
| `action` | Validated future settings; no hook or stop execution |
| `notify` | Only explicitly referenced environment variables enable notifications; cooldown and dry-run opt-out apply |
| `providers` | Validated future settings; no metadata calls even when permission is enabled |
| `storage.retention_days` | Daily cleanup of SQLite summaries, periods, events, controls, and per-period notification attempts; bounded channel cooldown state persists |

Notification `_env` fields and `api_key_env` hold environment-variable names, never values. The ntfy base URL is intended to be non-secret. Never put credentials, real webhook URLs, or secret-bearing commands in example configs or logs. Remote destinations require HTTPS, with explicit loopback HTTP allowed for local ntfy tests; see [notification setup](notifications.md).

Memory fields ending `_mb` mean MiB (1,048,576 bytes). Network MB/s is decimal (1,000,000 bytes/s); the historical `_mbps` suffix means bytes, not megabits. CPU percentage is host-wide utilization, separate from the daemon's own per-core CPU budget.

Linux network accounting reads top-level interfaces from `/proc/net/dev`, excludes loopback, and skips interfaces with a `master` or `upper_*` link in `/sys/class/net`. This avoids normal bond/bridge/VLAN member duplication and retains container Ethernet interfaces. Counter resets or interface-set changes invalidate the interval. Unusual network topologies require manual validation.

Ten-second history stays in bounded memory; persistent samples are minute summaries. SQLite WAL supports CLI controls alongside the daemon. A JSONL line can repeat after a crash between log flush and acknowledgement; `event_id` identifies duplicates. Lifetime file locks prevent duplicate daemons. The JSON pidfile records PID and process creation identity. Linux signalling uses pidfds when available; Mac uses birth-time and lock checks.

Keep state on a local filesystem with reliable locking and SQLite WAL support. The tool creates private state files, but existing user-directory permissions remain the user's responsibility. Full process command lines are used in memory for regex matching and are not stored in samples/events.

Schema 2 migrates Phase 1 databases transactionally. Historical rates remain unknown rather than being inferred from current config. See [costs](costs.md) for snapshot, report-window, and JSON details. The JSONL audit file remains append-only and needs operational rotation in long deployments.
