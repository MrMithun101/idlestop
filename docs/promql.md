# Optional PromQL cost and health examples

The [recording rules](prometheus-rules.yml) complement [prometheus.yml](prometheus.yml). They do not add exporter metrics, dashboards, alerts, notifications or machine actions. The exporter [API 1 names/types/labels](exporter.md#stable-metric-names-and-meanings) stay unchanged. Rules use Prometheus's `job` and `instance` target labels; no UID/PID labels or per-user charges are introduced.

## Load and validate

Keep the rule file next to your copied Prometheus config and add this **top-level** key to that config:

```yaml
rule_files:
  - prometheus-rules.yml
```

The basic scrape example does not load these rules automatically. They assume the job is named `idlestop`; edit selectors if you choose a different name. Keep each `(job, instance)` pair unique. Validate before starting/reloading your own Prometheus:

```sh
promtool check rules docs/prometheus-rules.yml
promtool test rules tests/prometheus/rules.test.yml
```

Use official Prometheus/promtool **3.16.0**, the same release as integration acceptance. The rules evaluate once per minute, using five-minute lookbacks. Their derived series use `idlestop:` names and are separate from exporter API metrics.

## Queries and units

| Query | Meaning |
| --- | --- |
| `idlestop:priced_waste_dollars:rate5m * 300` | Estimated **priced subtotal** increase over five minutes, USD; may exclude unpriced idle time |
| `idlestop:full_waste_dollars:rate5m * 300` | Estimated full qualified-idle waste increase over five minutes, USD; unavailable when full cost is unknown |
| `idlestop:accepted_requests:rate5m * 300` | Extrapolated accepted stop/terminate requests over five minutes; not confirmed shutdowns or billing savings |
| `idlestop:cost_unpriced` | 1 if the counter epoch contains any unpriced idle time; 0 if the epoch is completely priced |
| `idlestop:monitor_unhealthy` | 1 for down, stale, unknown or missing health families on a configured target; 0 only when scrape/freshness/telemetry indicators all pass |
| `absent(up{job="idlestop"})` | 1 when Prometheus has no current `up` series for this job; investigate missing/removed scrape configuration |

Rates are recorded per second; multiplying by **300 seconds** gives a five-minute extrapolated increase. Prometheus adjusts `rate`/`increase` for observed counter decreases and extrapolates to the window edges. Even request estimates can be fractional. These are observed-counter estimates, not a billing ledger or an exact audit count. Use retained idlestop reports/action records for local evidence. Do not multiply a five-minute rate by an hour and label it observed hourly cost; change the lookback and its epoch guard together for another window.

## Unknowns, staleness and epochs

- A priced subtotal is never relabeled as full cost. Full-cost rules require the current full-dollar family to exist and zero unpriced epoch seconds. This matters because a range function can still see older full-price samples after the current family disappears.
- Derived rate series are withheld when monitoring is unhealthy. Missing output means unavailable, not zero waste or zero requests. Do not fill absent series with `or vector(0)`. The unpriced flag describes the whole epoch, not only the latest window; it can itself be absent when the exporter cannot be scraped.
- `monitor_unhealthy` falls back to 1 when an `up` target exists but required health families are missing. If the target itself disappears, the rule has no row: use the explicit `absent(up...)` query or an expected-target inventory. Absence is not evidence of health.
- A health value of 0 reflects a successful scrape and the exporter's persisted heartbeat/telemetry checks. It does not independently probe the process, physical GPUs or provider. GPU utilization omitted by stale/unknown telemetry must remain missing, not be converted to 0%.
- Normal monitor/exporter restarts retain counters and epoch. A replaced database starts a new epoch; rates are withheld for a lookback containing an epoch change, avoiding a merged estimate across independent histories. Prometheus still handles numerical counter resets; the epoch guard is an additional continuity check. There must be enough samples for a rate.

## What is actually tested

Seven synthetic promtool cases cover fresh/priced, stale, unknown telemetry, newly unpriced full-cost omission, scrape failure, missing health families, and a database epoch/counter reset. The unpriced case demonstrates that the raw range function still returns an old-data estimate while the guarded full-cost series disappears. The reset case verifies Prometheus's extrapolated request increase separately while the derived cross-epoch series is withheld.

CI runs the same files with official promtool inside the existing non-root Prometheus acceptance image, external networking disabled. This does not scrape a provider or notify anyone. To repeat that check:

```sh
docker build -f tests/integration/Dockerfile -t idlestop-test .
docker build -f tests/integration/Prometheus.Dockerfile -t idlestop-prometheus-test .
docker run --rm --network none --cap-drop ALL --security-opt no-new-privileges idlestop-prometheus-test promtool check rules /app/docs/prometheus-rules.yml
docker run --rm --network none --cap-drop ALL --security-opt no-new-privileges idlestop-prometheus-test promtool test rules /app/tests/prometheus/rules.test.yml
```

Official references checked 2026-12-06: [recording rules](https://prometheus.io/docs/prometheus/latest/configuration/recording_rules/), [rate/increase/changes](https://prometheus.io/docs/prometheus/latest/querying/functions/), [vector matching and set operators](https://prometheus.io/docs/prometheus/latest/querying/operators/), [rule unit tests](https://prometheus.io/docs/prometheus/latest/configuration/unit_testing_rules/).
