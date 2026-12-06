# Phase 5 report — exporter and attribution

Date: 2026-12-06. **Phase 5 is complete: an actual isolated Prometheus scraped and queried the endpoint, and automated attribution/counter tests pass. Phase 6 has not started.** This phase was authorized in [D-052](../../DECISIONS.md#d-052-phase-5-adds-metrics-and-report-only-attribution-then-stops). Earlier physical GPU/RunPod/phone acceptance remains pending; none is inferred from a scrape of synthetic data.

## What was built

- Explicit foreground `idlestop exporter`, standard-library only, default `127.0.0.1:9877/metrics`, literal-IP binds and optional `--stale-after`. It reads short SQLite snapshots without starting monitoring, sampling devices, migrating data, notifying or calling providers.
- The five required metric families plus explicit priced-subtotal, unpriced-time, epoch and freshness/telemetry families. Names, types, units and label meanings are documented as [stable API 1](../exporter.md). GPU labels are UUIDs; no UID/process/provider-secret labels.
- Persistent counter epoch, qualified observed IDLE/WARNING seconds, historical price accounting and accepted-request stop counts. Retention/restarts do not reset counters; upgrades do not fabricate earlier history. Unknown full cost is omitted rather than replaced by its priced subtotal. A watermark avoids recounting repeated/backward timestamps; accepted actions are deduplicated.
- Bounded real HTTP serving, fixed errors/no request-path logs, no reverse DNS, four connection slots, two-second socket timeouts, short query-only reads, graceful SIGTERM/Ctrl-C and independent exporter lifecycle. Missing/unsupported/corrupt data returns 503; stopped/stale/unknown observations retain counters but omit GPU load and show UNKNOWN.
- Opt-in `attribution.enabled: false` by default. Verified numeric effective UIDs, conservative PID/UID-namespace alignment, independent owner-list completeness, bounded per-process evidence and explicit unknown buckets. No usernames, argv or per-user metric labels.
- Independent observed-minute idle-holder shares, equal per process then grouped by UID, separate memory-time evidence, partial-minute shutdown flush, retention, approximate range clipping and additive text/JSON report fields. No per-user dollar charges or enforcement input.
- [Sample prometheus.yml](../prometheus.yml), rootless real Prometheus/promtool acceptance in CI, observability memory checks and `0.1.0.dev5`. No release workflow, publishing, issue creation or other Phase 6 work.

Work through final implementation `7a7bc50` is split into eleven small commits, including approved scope and guides; evidence/report commits follow. This remains an unpublished development package.

## Files added or changed

| Files | Purpose |
| --- | --- |
| `src/idlestop/exporter.py` | Read-only snapshot, stable text renderer, bounded HTTP server and signal lifecycle |
| `src/idlestop/attribution.py` | Private UID share models, conservative minute accumulator and report aggregation |
| `src/idlestop/storage.py` | Transactional schema 5/6 migrations, durable counters/watermarks/action deduplication, UID aggregates and retention |
| `src/idlestop/host.py`, `gpu/base.py` | Opt-in effective UID evidence and independent enumeration completeness |
| `src/idlestop/gpu/{nvml,smi,mock}.py` | Owner-list health, conservative compute-only fallback and explicit synthetic UID support |
| `src/idlestop/{config,daemon,reporting,cli}.py` | Default-off setting, observation-only integration, stopped/fresh metadata, report fields and thirteenth CLI command |
| `src/idlestop/__init__.py`, `pyproject.toml` | Development version `0.1.0.dev5`; no new runtime dependency |
| `tests/unit/test_{metric_counters,exporter,attribution,attribution_reporting}.py` | Counter scope, uncertainty, private/read-only snapshots, shares, migration and report math |
| `tests/unit/test_{process_cpu,backends,storage,reporting,diagnosis_storage}.py` | UID/namespace/owner-health checks and updated schema regressions |
| `tests/integration/test_{exporter_http,attribution_daemon}.py` | Actual loopback HTTP, bounded slots, default-off privacy and real daemon/SQLite integration |
| `tests/scenarios/test_cost_reports.py` | All ten scenarios retain exact reports and assert matching persistent counters |
| `scripts/{verify_prometheus_scrape,check_observability_memory}.py` | Actual Prometheus query acceptance and attributed monitor/exporter RSS |
| `tests/integration/Prometheus.Dockerfile`, `.github/workflows/ci.yml` | Official scraper binaries, rootless runtime network isolation and acceptance/RSS gates |
| `docs/{exporter,attribution}.md`, `prometheus.yml` | Stable API, access model, UID privacy, exact commands and sample config |
| `README.md`, `docs/{configuration,costs,diagnosis,safety}.md` | Current scope, defaults, counter/attribution boundaries and existing-feature guidance |
| `docs/benchmarks/phase-5-{macos,linux}.json`, `DECISIONS.md`, `docs/reports/phase-4.md`, this report | Raw evidence/provenance, choices, historical approval record and handoff |

Attribution is separate from pure diagnosis and enforcement. The daemon's routine cost query skips historical findings **and** attribution, so growing report history is not queried on every sample. The exporter never constructs `Storage` (which can migrate); its reader uses `mode=ro` plus query-only SQLite transactions.

## How to try it

From this checkout, using its path on Mac (substitute your checkout path on Linux):

```sh
cd /Users/mithunselvananthan/Documents/ChatGPT/idlestop
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
idlestop --version
idlestop demo --seconds 0 --price 2
```

The offline regression still reports **$15.00 estimated waste / $14.67 estimated would-have-saved** at the synthetic $2/hour. It sends nothing, creates no home and executes no hook/provider action.

To inspect metrics without a GPU, choose a fresh home (init refuses an existing config):

```sh
idlestop init --yes --provider none --price 2 --home /tmp/idlestop-phase5-trial
idlestop start --mock active_training --home /tmp/idlestop-phase5-trial
idlestop exporter --home /tmp/idlestop-phase5-trial
```

Keep that foreground exporter terminal open. In another terminal:

```sh
curl --fail http://127.0.0.1:9877/metrics
promtool check config docs/prometheus.yml
prometheus --config.file=docs/prometheus.yml
```

Prometheus/promtool must be installed for the last two commands; the isolated Docker check below supplies verified binaries without a host installation. During the first sixty-second network warm-up the GPU series is intentionally absent/UNKNOWN; counters/health still expose observed status. Steady active training keeps qualified idle cost zero. Stop the exporter with Ctrl-C, and stop the monitor separately with `idlestop stop --home /tmp/idlestop-phase5-trial`. Neither stops the machine.

For UID reporting, explicitly enable `attribution.enabled: true` in a reviewed config and restart monitoring. Use `idlestop report --all` or `--json` after observed idle-holder intervals. Read [identity/privacy rules](../attribution.md) first. Unverified container identity must remain unknown; do not elevate privileges to make a demo pass. A fast synthetic verification of two known UID shares is:

```sh
python scripts/check_observability_memory.py
```

This uses a real daemon with FakeClock and explicit synthetic UIDs, then a real temporary loopback exporter. It asserts **1,800 GPU-seconds each** for UIDs 1000/2000 and **$0.33 machine waste**, without inventing user charges. It deletes temporary state and enables no real provider, hook or notification.

To reproduce the actual Prometheus acceptance:

```sh
docker build -f tests/integration/Dockerfile -t idlestop-test .
docker build -f tests/integration/Prometheus.Dockerfile -t idlestop-prometheus-test .
docker run --rm --network none --cap-drop ALL --security-opt no-new-privileges idlestop-prometheus-test
```

Build-time package/image downloads precede runtime isolation. The runtime has loopback only, runs as UID 10001, validates config/metrics with promtool, and makes real PromQL queries of the exporter using a synthetic persisted snapshot. This is not a physical GPU/provider test.

Developer verification:

```sh
ruff check src tests scripts
ruff format --check src tests scripts
mypy --strict src/
pytest --cov=idlestop --cov-report=term-missing --cov-report=xml
coverage report --include='src/idlestop/detector.py' --fail-under=85
coverage report --include='src/idlestop/policy.py' --fail-under=85
coverage report --include='src/idlestop/cost.py' --fail-under=85
python -m build
python scripts/check_notification_memory.py
python scripts/check_provider_memory.py
python scripts/check_diagnosis_memory.py
python scripts/check_observability_memory.py
```

## Test results

Actual final local Python 3.12.5 summary:

```text
Required test coverage of 75.0% reached. Total coverage: 91.52%
============================= 473 passed in 51.24s =============================
```

| Check | Result |
| --- | --- |
| Final Mac Python 3.12.5 | 473 passed, 91.52% overall coverage |
| Final local Python 3.9 | 473 passed in 30.19s; strict mypy also passed |
| Hosted Linux Python 3.9/3.10/3.11/3.12 | All tests passed on every version |
| Detector / policy / cost | 100% / 100% / 99%, including branches; ≥85% gates passed |
| Attribution / exporter / ordinary reports | 96% / 86% / 100%, including branches |
| Ruff lint/format; strict mypy | Passed; 91 formatted Python files / 42 typed source files |
| Rootless CI | Runtime external network disabled/capabilities dropped; tests, four RSS checks and real Prometheus acceptance passed |
| Real scraper acceptance | Prometheus 3.16.0, promtool config/text checks passed; `up=1`, GPU=75%, idle=10s, estimated waste=0.005555555555555556 USD, stops=0 |
| Fresh normal wheel | `0.1.0.dev5`, exact-cost/diagnosis demos, empty attribution JSON, real installed HTTP exporter, read-only counters and SIGTERM exit 0 passed |
| Docs/config/package | Documented YAML equals validated defaults; wheel/source build and local link/anchor checks passed |
| Real GPU/UID namespace/RunPod/phone | Not established by mocks or a synthetic scrape; earlier manual acceptance remains pending |

[CI run 47705144071](https://github.com/MrMithun101/idlestop/actions/runs/47705144071) passed all six jobs on final implementation `7a7bc50`. Earlier runs `47704455630` and `47704168968` also passed before the final ownership-label consistency correction. Documentation/report commits follow runtime verification. This desktop environment hides editable `.pth` files between tool calls, so the local coverage command used `PYTHONPATH=src .venv/bin/python -m pytest --cov=idlestop --cov-report=term-missing --cov-report=xml`; fresh ordinary wheel installs and Linux CI worked independently.

Counter tests cover exact historical prices, all ten scenario totals, retention/restarts, unknown telemetry/prices, explicit zero, backwards/repeated timestamps, no upgrade backfill, failed/unknown action delivery and duplicate acceptance. HTTP checks cover actual sockets/content type, stopped/stale/future status, omission rather than zero, unsupported paths/methods, bounded slots, no DNS, no provider/GPU query, read-only snapshots and no home creation/migration. Attribution checks cover effective-vs-real UID, namespace maps/denials, PID/UID changes, default-off collection, equal shares/unknown denominator, complete-vs-name visibility, limits, gaps, independent diagnosis/grace behavior, partial flush, migration, retention, boundary proration, synthetic scope separation and memory evidence. Existing enforcement/provider/hook/notification regressions remain passing.

## Resource evidence

Raw [Mac results](../benchmarks/phase-5-macos.json) and [rootless Linux results including real scrape output](../benchmarks/phase-5-linux.json) identify measured source `7a7bc50`; Linux also identifies CI run/job provenance. These are **RSS smoke checks, not a fresh thirty-minute Phase 5 CPU benchmark**.

| Peak measurement, bytes | Mac Python 3.12.5 | Rootless Linux Python 3.12.16 |
| --- | ---: | ---: |
| Attributed mock monitor | 49,479,680 | 48,422,912 |
| Separate exporter child | 46,120,960 | 48,230,400 |
| Monitor + exporter upper bound | 95,600,640 | 96,653,312 |
| Three-channel notification monitor | 53,772,288 | 52,961,280 |
| Diagnosis monitor + reports | 43,565,056 | 42,450,944 |
| Mock enforce/CLI/TLS resident | 53,346,304 | 52,199,424 |
| AWS SDK helper | 78,217,216 | 64,151,552 |
| GCP auth helper | 47,366,144 | 52,113,408 |
| AWS resident + helper upper bound | 131,563,520 | 116,350,976 |
| GCP resident + helper upper bound | 100,712,448 | 104,312,832 |

Each measured **monitor and standalone exporter** passes its strict <60,000,000-byte gate. The exporter is an additional **long-lived** process: combined observability memory exceeds 60 MB. SDK helper/combined costs also exceed it transiently under the earlier [D-039](../../DECISIONS.md#d-039-isolate-the-optional-aws-sdk-from-the-resident-monitor) interpretation. These are separate workloads, not a claim about all combinations at once. Upper bounds sum separately measured high-water marks, not simultaneous samples or PSS. Exporter child peak uses `RUSAGE_CHILDREN` maximum; it dominates the small process-identity helper used on Mac.

A fresh base-wheel environment also passed the full attributed-monitor/exporter lifecycle: **54,689,792 / 46,120,960 bytes**, with a **100,810,752-byte combined upper bound**. Its actual dependency versions are recorded separately in the Mac artifact; no optional provider extras were installed. This validates ordinary packaging as well as the development environment without implying identical memory across dependency versions.

The attribution smoke runs the actual daemon and report path, validates two synthetic UID shares, and starts/queries/terminates a real exporter child. Notification/provider checks retain real CLI/TLS/SDK construction with mocked responses. Diagnosis still asserts 202 windows, correct findings and separate allocation math. Actual Prometheus has its own memory/storage costs; those are not included in the exporter RSS gate or combined monitor/exporter sum.

Historical long-duration CPU/RSS results remain in the [Phase 1 report](phase-1.md#resource-measurements). They are not new proof of Phase 5 CPU cost. No fresh <1% CPU claim is made from accelerated replay, and physical driver overhead, every GPU/owner count, SQLite latency, arbitrary hooks/auth plugins or high scrape load are not covered by these representative smokes.

## Decisions made

- [D-052](../../DECISIONS.md#d-052-phase-5-adds-metrics-and-report-only-attribution-then-stops): Phase 4 approval, Phase 5 scope and stop-before-Phase-6 boundary.
- [D-053](../../DECISIONS.md#d-053-explicit-foreground-exporter-with-a-loopback-default): your standard-library foreground/read-only/loopback choice and explicit remote access trade-off.
- [D-054](../../DECISIONS.md#d-054-counters-persist-from-the-upgrades-first-observation): your durable epoch/counter, UUID-label, unknown-cost and accepted-stop semantics.
- [D-055](../../DECISIONS.md#d-055-user-attribution-is-opt-in-numeric-and-report-only): your default-off numeric UID privacy choice and no user charges/metric labels.
- [D-056](../../DECISIONS.md#d-056-attribute-observed-minutes-to-verified-effective-uids): your effective UID/independent minute choices, unknown denominator and range approximation.
- [D-057](../../DECISIONS.md#d-057-validate-the-stable-text-endpoint-with-an-actual-isolated-prometheus): verified official scraper/API/text contracts, bounded endpoint, real acceptance and separate process memory disclosure.

## Known limitations / open questions

- Heartbeat freshness is not a live process/provider probe. Abrupt crashes can look fresh until expiry; clean stop marks the flag false. A scrape cannot establish physical GPU visibility, actual shutdown, ended billing or phone delivery.
- The basic endpoint has no authentication/TLS and is unsuitable for public internet exposure. Restrict explicit remote binds. SQLite WAL reads still require supported local locking/coordination behavior; missing/old/unavailable data produces 503 rather than automatic repairs.
- Counters begin at the Phase 5 epoch, not machine lifetime. Database replacement resets them; earlier deleted history is not recoverable. An epoch with unpriced idle time never silently becomes fully priced after a config change. Stop counts represent accepted requests, including termination, not confirmed power-offs.
- Effective UIDs are observed credentials, not permanent people. Namespace/remapping/denied-read/SMI completeness limits can leave attribution unknown. Per-process equal time sharing is explainable evidence, not causal responsibility or a bill. Memory-time uses separate reported quantities.
- Sampling cannot time sub-interval owner changes exactly. Gaps and ambiguous identity are withheld/unknown; report boundary proration is approximate. Crashes can lose a pending attribution minute; disabling collection leaves retained opted-in numeric records until retention.
- Exporter and Prometheus are separate long-lived services with additional memory/storage costs. Current smokes do not establish all-hardware or long-duration CPU budgets. Existing provider/hook/in-flight cancellation/notification/JSONL rotation caveats remain in earlier reports.
- Actual Linux GPU/UID alignment and live RunPod/GPU/phone acceptance still need user validation. No real provider mutation, valuable-data hook or external notification was attempted for Phase 5. Vast remains separate Phase 3b.
- Phase 6 release, trusted publishing, release docs/GIF and issue creation have not started. No PyPI/TestPyPI upload occurred.

All Phase 5 product choices are resolved. **Work stops here before Phase 6 until you approve the next phase.**

## Approval record

Mithun approved Phase 5 and authorized Phase 6 in chat on 2026-12-06, with small, frequent commits and a Phase Report before any Phase 7 work.
