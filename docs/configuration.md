# Configuration reference — Phase 5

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

diagnosis:
  enabled: true
  window: 5m
  min_coverage: 0.8
  holding_idle_fraction: 0.9
  holding_memory_mb: 256
  low_util_threshold: 40
  cpu_threshold: 80
  cpu_high_fraction: 0.5
  min_cycles: 3
  max_busy_burst: 60s
  partial_idle_fraction: 0.8
  peer_busy_fraction: 0.2

attribution:
  enabled: false

action:
  cancel_window: 10m
  pre_stop_hook: null
  pre_stop_hook_timeout: 5m
  on_hook_failure: abort
  mode: stop
  full_machine_gpu_uuids: []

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
  vast:
    api_key_env: CONTAINER_API_KEY
  aws: {}
  gcp: {}
  generic:
    stop_command: null
    terminate_command: null

storage:
  retention_days: 30
```

| Group | Current behavior |
| --- | --- |
| `enforce`, `action.mode` | Dry by default; --enforce is per-run. Terminate needs config plus --i-understand-terminate-deletes-data on every start; the acknowledgement alone does not enable enforce |
| `detection` | Fully used; idle window must be at least the sample interval |
| `diagnosis` | Read-only findings; window must be at least twice sample interval. Disabling stops new collection, not reports of retained history. Changes require restart; historical rules stay recorded |
| `attribution` | Opt-in numeric effective UID aggregates; default off. Uses `diagnosis.holding_memory_mb` as the minimum holder allocation, independently of diagnosis/enforcement eligibility. Disabling stops new collection, not retained reports |
| `provider` | Pins local action target; RunPod/Vast auto discovery uses local runtime markers; explicit AWS/GCP permits metadata/auth/API traffic; auto metadata requires its opt-in flag |
| `price_per_hour` | Whole-machine USD/hour; start --price overrides for the run; historical periods snapshot it |
| `savings_cap_hours` | Snapshotted accepted-request forecast cap; unknown restart uses it, and estimates are attributed to acceptance date |
| `action` | Warning window, real safety hook and failure policy in enforce/test-stop; full-machine UUID declaration when independent count is unavailable |
| `notify` | Explicit environment references; per-channel/per-kind cooldown, one attempt per kind per period. Dry-run opt-out does not disable enforce warnings |
| `providers` | RunPod/Vast env-name references, standard optional AWS/GCP auth, separate Generic stop/terminate commands; no arbitrary remote target setting |
| `storage.retention_days` | Daily cleanup of SQLite summaries, diagnosis windows, periods, events, controls, and per-period notification attempts; bounded channel cooldown state persists |

Notification `_env` fields and `api_key_env` hold environment-variable names, never values. The ntfy base URL is intended to be non-secret. Never put credentials, real webhook URLs, or secret-bearing commands in example configs or logs. Remote destinations require HTTPS, with explicit loopback HTTP allowed for local ntfy tests; see [notification setup](notifications.md).

Memory fields ending `_mb` mean MiB (1,048,576 bytes). Network MB/s is decimal (1,000,000 bytes/s); the historical `_mbps` suffix means bytes, not megabits. Host CPU is machine-wide utilization. Diagnosis owner CPU is percent of one core and may exceed 100%; neither is the daemon's own per-core CPU budget.

Linux network accounting reads top-level interfaces from `/proc/net/dev`, excludes loopback, and skips interfaces with a `master` or `upper_*` link in `/sys/class/net`. This avoids normal bond/bridge/VLAN member duplication and retains container Ethernet interfaces. Counter resets or interface-set changes invalidate the interval. Unusual network topologies require manual validation.

Ten-second history stays in bounded memory; persistent samples are minute summaries. SQLite WAL supports CLI controls alongside the daemon. A JSONL line can repeat after a crash between log flush and acknowledgement; `event_id` identifies duplicates. Lifetime file locks prevent duplicate daemons. The JSON pidfile records PID and process creation identity. Linux signalling uses pidfds when available; Mac uses birth-time and lock checks.

Keep state on a local filesystem with reliable locking and SQLite WAL support. The tool creates private state files, but existing user-directory permissions remain the user's responsibility. Full process command lines are used in memory for regex matching and are not stored in samples/events.

Schema 6 migrates older databases transactionally, retaining attempts/cooldowns, action records, diagnosis and unknown legacy rates. It adds persistent upgrade-epoch counters and opt-in UID aggregates, without inventing deleted metrics or missing ownership history. Historical prices/rules are not inferred from current config. See [costs](costs.md) for JSON schema 2, [diagnosis](diagnosis.md) and [attribution](attribution.md) for additive report fields, and [safety](safety.md)/[providers](providers.md) before enabling enforcement. The JSONL audit file remains append-only and needs operational rotation in long deployments.

The separate [exporter](exporter.md) is configured by explicit command flags, not auto-started from YAML: `--host 127.0.0.1`, `--port 9877`, optional `--stale-after`. It does not load config or provider credentials to scrape a database. Default freshness is max(60 seconds, three recorded sample intervals). Attribution UIDs are retained only after explicit opt-in; all existing default configs continue with attribution disabled.
