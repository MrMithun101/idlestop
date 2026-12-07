# Prometheus exporter — stable API 1

`idlestop exporter` serves the monitor's persisted metrics. It is a separate foreground process, defaults to **127.0.0.1:9877**, and never samples GPUs, starts monitoring, sends notifications or calls providers. It uses the standard library; no exporter runtime extra is required.

From an installed checkout, with a monitor already writing the selected home:

```sh
idlestop exporter --home /path/to/monitor-home
# In another terminal:
curl --fail http://127.0.0.1:9877/metrics
```

Stop the exporter with Ctrl-C or SIGTERM. This does not stop the monitor or machine. `idlestop stop` controls the monitor, not this separate foreground exporter. All commands support the usual global/command-level `--home` and `IDLESTOP_HOME` precedence. Exporter startup does not load provider credentials or migrate an existing database.

Use a current Phase 5 monitor to initialize the new metrics. A missing, old, corrupt or not-yet-observed database returns **503** without creating a home or fabricating counters. The endpoint reads one short SQLite transaction with `mode=ro`/query-only access. SQLite may use/create WAL coordination files; do not point it at a live database with `immutable=1`. Reliable local filesystem locking is still required.

## Scrape configuration

The ready-to-use [prometheus.yml](prometheus.yml) scrapes `127.0.0.1:9877` every 15 seconds with a five-second timeout. Run Prometheus on the same host/network namespace, or deliberately configure a reachable private bind address:

```sh
promtool check config docs/prometheus.yml
prometheus --config.file=docs/prometheus.yml
```

For another port: `idlestop exporter --port 9880`. `--host` accepts a literal IPv4/IPv6 address and performs no DNS lookup. **An explicit non-loopback bind exposes unauthenticated plaintext metrics.** Keep it on a restricted trusted network or behind your own authenticated TLS proxy. The built-in server is not a public internet service. GPU UUIDs and utilization are visible to scrapers; usernames, UIDs, PIDs, command arguments, provider targets, endpoints and secrets are not labels.

Only exact `GET /metrics` and `HEAD /metrics` are supported. Other paths/query strings return 404; unsupported methods are rejected. Text uses UTF-8, final newline, `HELP`/`TYPE`, and `Content-Type: text/plain; version=0.0.4; charset=utf-8`. Responses are not cached. Four concurrent requests, two-second socket timeouts and short SQLite reads bound the server's work. It does not block the monitoring process or log raw request paths/exceptions.

## Stable metric names and meanings

Names, types, units and label meanings below are API 1. Additional families may be added compatibly. Changing an existing meaning/name/label requires a documented contract version; no per-user or per-process labels are promised.

| Metric | Type / labels | Meaning |
| --- | --- | --- |
| `idlestop_gpu_utilization{gpu}` | Gauge; `gpu` is the physical GPU UUID | Latest complete GPU utilization, **0–100 percent**, not a 0–1 ratio. No sample when telemetry is unknown/stale/stopped |
| `idlestop_machine_state{state}` | Gauge, one-hot | `ACTIVE`, `IDLE`, `WARNING`, `PRE_STOP_HOOK`, `STOPPING`, `STOPPED`, `STOP_FAILED`, `UNKNOWN`; UNKNOWN supersedes policy state when observations cannot be trusted |
| `idlestop_idle_seconds_total` | Counter, no labels | Qualified observed IDLE/WARNING seconds since the counter epoch; excludes qualification, hook/stop execution, gaps and restart downtime |
| `idlestop_estimated_waste_dollars_total` | Counter, no labels | Estimated full USD waste since epoch; sample omitted if any counted idle time is unpriced |
| `idlestop_priced_waste_dollars_total` | Counter, no labels | Estimated **priced subtotal** only; never silently substitutes for the full unknown total |
| `idlestop_unpriced_idle_seconds_total` | Counter, no labels | Counted qualified idle time without a historical rate |
| `idlestop_stops_total` | Counter, no labels | Accepted stop/terminate requests, counted once per action; **not confirmed shutdowns or avoided bills** |
| `idlestop_counter_epoch_seconds` | Gauge, no labels | Unix timestamp of the first Phase 5 observation or eligible accepted request |
| `idlestop_snapshot_fresh` | Gauge, no labels | 1 when the persisted monitor-running flag and heartbeat age are fresh; no live PID/provider probe |
| `idlestop_telemetry_known` | Gauge, no labels | 1 when that fresh snapshot has complete supported GPU telemetry and a recognized state |
| `idlestop_heartbeat_age_seconds` | Gauge, no labels | Persisted heartbeat age; omitted if its timestamp is in the future |

The one-hot state always has one sample equal to 1. `STOPPED` retains the policy meaning **request accepted**, not independently verified power-off. The server does not expose rate forecasts or partial-GPU allocations as machine waste. Monetary counters retain decimal precision rather than rounding every observation to cents.

Default freshness is `max(60 seconds, 3 × recorded sample_interval)`. Override with a positive duration, for example `--stale-after 2m`. A clean monitor shutdown marks the persisted running flag false immediately. An abrupt crash can look fresh until expiry; this is heartbeat evidence, not a process-liveness guarantee. Unknown/stale valid snapshots return 200 with durable counters, UNKNOWN state and no GPU load samples. Do not interpret an omitted GPU series as zero utilization. Scrape failure (503) makes Prometheus's own `up` become 0.

## Counter scope and unknown cost

SQLite schema 5 adds counters; schema 6 adds attribution. A current monitor starts the counter epoch without backfilling retained or deleted earlier history. Counters persist independently of daily retention and monitor/exporter restarts. Replacing/removing the database resets them, which Prometheus must treat as a counter reset. The exporter never updates them.

Idle accounting shares the existing observed interval and historical price snapshots. A watermark prevents repeated/backward wall timestamps from counting the same interval twice. Missing telemetry, late sampling and restart gaps add no time. Qualified machine totals match the existing scenario reports; they differ from raw GPU idleness and the separate [user attribution](attribution.md).

Only durably recorded request acceptances count as stops. If a provider kills its sender before acknowledgement is persisted, delivery can remain unknown and the exporter does not invent a stop.

If any counted idle time was unpriced, the full dollar-total sample stays unavailable for that epoch. Later config changes and report `--price` do not reprice it. The priced subtotal and unpriced seconds remain available. An explicit zero rate is a known rate, producing a genuine zero. Accepted stops count only eligible new actions after the upgrade and are deduplicated durably. Failed/uncertain delivery and a read-only `test-stop` never increment stops.

The exporter is an **additional long-lived process**. Its RSS and the monitor's RSS are measured separately; their combined footprint can exceed the monitor's 60 MB budget. See the [Phase 5 report](reports/phase-5.md). This is separate from transient SDK helper memory, and neither combined sum is claimed below 60 MB.

## Reproduce the actual scrape acceptance

With Docker available, these build-time dependency downloads are followed by runtime isolation:

```sh
docker build -f tests/integration/Dockerfile -t idlestop-test .
docker build -f tests/integration/Prometheus.Dockerfile -t idlestop-prometheus-test .
docker run --rm --network none --cap-drop ALL --security-opt no-new-privileges idlestop-prometheus-test
```

The container runs as UID 10001 and starts the real exporter command and official Prometheus 3.16.0 on loopback. `promtool` validates config/text; real PromQL queries assert `up=1`, synthetic GPU utilization 75%, ten observed idle seconds, estimated waste `10 × $2 / 3600`, and zero accepted stops. Counter snapshots must remain unchanged by scrapes. The fixture is synthetic persisted data, not a real GPU/provider claim. No external runtime network is available. CI repeats this acceptance.

Official sources checked 2026-12-06: [exposition format](https://prometheus.io/docs/instrumenting/exposition_formats/), [metric types](https://prometheus.io/docs/concepts/metric_types/), [naming](https://prometheus.io/docs/practices/naming/), [scrape configuration](https://prometheus.io/docs/prometheus/latest/configuration/configuration/#scrape_config), [promtool](https://prometheus.io/docs/prometheus/latest/command-line/promtool/), [query API](https://prometheus.io/docs/prometheus/latest/querying/api/#instant-queries), [official release](https://github.com/prometheus/prometheus/releases/tag/v3.16.0), [SQLite WAL readers](https://sqlite.org/wal.html#read_only_databases), [Python server limitations](https://docs.python.org/3/library/http.server.html).

## Optional query examples

See [PromQL cost/health examples](promql.md) and the [recording rules](prometheus-rules.yml). They preserve unknown costs, priced subtotals, health and counter-epoch continuity; the exporter API remains unchanged. Official promtool tests cover seven synthetic cases in the same rootless image as scrape acceptance.
