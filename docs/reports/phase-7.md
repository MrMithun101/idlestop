# Phase 7 report — four completed starter issues

Date: 2026-12-07. **Phase 7 is complete: issues #1–#4 are implemented, verified and closed.** Mithun selected this scope after approving Phase 6; [D-063](../../DECISIONS.md#d-063-phase-7-completes-the-four-bounded-starter-issues) records the choice and unpublished version **0.1.1.dev7**. No Phase 8 work or package upload is included. The published TestPyPI 0.1.0 artifacts remain unchanged.

## What was built

- **[#1 Optional user-level systemd example](https://github.com/MrMithun101/idlestop/issues/1):** foreground monitor unit and Linux VM guide, explicit venv/state paths, private umask, bounded stop and failure restart. A pre-start guard refuses enforcing/terminate config and emits a fixed error for malformed config values. No service is installed/enabled automatically. The verifier runs real systemd-analyze and actual mock foreground starts/SIGTERM cleanup without installing a unit.
- **[#2 Staggered two-GPU workload](https://github.com/MrMithun101/idlestop/issues/2):** seeded four-hour scenario with twenty-minute work hand-offs and stable GPU UUIDs. Dry-run and injected fake-provider enforcement never warn or stop; exact machine waste/savings remain zero. Partial-GPU findings remain separate. Boundary observations and ordinary installed-wheel demos verify the bundled fixture.
- **[#3 User-owned JSONL rotation](https://github.com/MrMithun101/idlestop/issues/3):** rename/create guide, optional logrotate config with 0600 mode, no compression and indefinite archives, plus real append/rotate/append verification. An in-flight old writer and existing follower stay on the old inode; restarting the reader sees the new file. Database inode/config/pid markers are preserved. No timer, deletion policy or new runtime dependency is installed.
- **[#4 PromQL examples](https://github.com/MrMithun101/idlestop/issues/4):** five opt-in recording rules, query guide and seven official promtool cases. Priced subtotals stay distinct from full cost; stale/missing/unknown data and epoch changes withhold derived rates. Missing full-cost series cannot be reconstructed from old range samples. Accepted-request estimates never imply confirmed shutdowns.
- Eight-job CI now covers the user-unit verifier, actual rootless logrotate, native-format rule validation and synthetic rule cases, alongside Python 3.9–3.12, quality, installed wheels, existing rootless integration/memory checks and a real isolated Prometheus scrape. README, contributor docs, changelog and issue status links describe the development examples.

Enforcement logic, cost definitions, database schema, notifications and exporter API 1 are unchanged. Version/data and developer examples are the runtime/package changes; the examples themselves are opt-in.

## Files added or changed

| Files | Purpose |
| --- | --- |
| `pyproject.toml`, `src/idlestop/__init__.py`, `CHANGELOG.md` | Approved unpublished development version and user-visible changes |
| `src/idlestop/data/scenarios/multi_gpu_staggered.yaml` | Seeded alternating GPU workload |
| `tests/scenarios/test_{replays,enforce_replays,cost_reports,diagnose_replays}.py` | Boundary, dry-run, mocked enforcement, exact totals and separate diagnostic assertions |
| `docs/systemd/idlestop.service`, `docs/systemd.md`, `scripts/verify_systemd_example.py` | Guarded user unit, setup/lifecycle guide and real syntax/process verification |
| `docs/logrotate.conf.example`, `docs/log-rotation.md`, `scripts/verify_log_rotation.py` | Operator-owned rotation and descriptor-boundary verification |
| `docs/prometheus-rules.yml`, `docs/promql.md`, `tests/prometheus/rules.test.yml` | Optional rule definitions, units/unknowns guidance and real promtool fixtures |
| `.github/workflows/ci.yml`, `tests/integration/{Dockerfile,Prometheus.Dockerfile}` | Real tool checks, non-root rotation and offline rule validation |
| `scripts/verify_installed_release.py` | New scenario acceptance from an ordinary installed wheel |
| `README.md`, `CONTRIBUTING.md`, `docs/{usage,safety,exporter,starter-issues,releasing}.md` | Discovery links, operating limits, closed issues and published/development version distinction |
| `DECISIONS.md`, `docs/reports/phase-6.md`, `docs/reports/phase-7.md`, `docs/benchmarks/phase-7.json` | Approval/scope, example trade-offs and final evidence |

## How to try it

From this checkout on Mac or Linux:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[dev]'
idlestop --version
idlestop demo multi_gpu_staggered --seconds 0 --price 2
python scripts/verify_log_rotation.py
```

Expected: `0.1.1.dev7`, **$0.00 estimated qualified-idle waste**, **$0.00 estimated would-have-saved**, and no real machine action. Rotation uses a disposable home; when logrotate is unavailable it exercises manual rename/exclusive create and labels that result. No GPU/credentials are required.

On Linux with systemd-analyze and idlestop on PATH:

```sh
python scripts/verify_systemd_example.py
```

This validates a temporary copy with adapted executable/state paths, then exercises its real foreground command using mock telemetry. It does not enable/install a service. For actual user-manager setup and the example's fixed paths, follow [systemd.md](../systemd.md).

With official promtool 3.16.0 available:

```sh
promtool check rules docs/prometheus-rules.yml
promtool test rules tests/prometheus/rules.test.yml
```

Or reproduce the actual Linux non-root checks with Docker:

```sh
docker build -f tests/integration/Dockerfile -t idlestop-test .
docker run --rm --network none --cap-drop ALL --security-opt no-new-privileges idlestop-test python scripts/verify_log_rotation.py --require-logrotate
docker build -f tests/integration/Prometheus.Dockerfile -t idlestop-prometheus-test .
docker run --rm --network none --cap-drop ALL --security-opt no-new-privileges idlestop-prometheus-test promtool check rules /app/docs/prometheus-rules.yml
docker run --rm --network none --cap-drop ALL --security-opt no-new-privileges idlestop-prometheus-test promtool test rules /app/tests/prometheus/rules.test.yml
```

The examples require deliberate operator configuration; they are not activated by copying/installing the Python package. The logrotate example needs an absolute user-owned path; the rule file must be explicitly loaded into your Prometheus config. See [rotation](../log-rotation.md) and [PromQL](../promql.md) before applying them to real state.

## Test results

Actual local Python 3.12.5 full-suite summary:

```text
Required test coverage of 75.0% reached. Total coverage: 91.52%
============================= 478 passed in 45.27s =============================
```

- **68 scenario checks passed** in 13.49 seconds. The new dry-run and mocked-enforcement cases assert zero warning/stop, waste, savings and dry-run potential; stable identities are checked immediately before/at/after every hand-off. Partial-GPU evidence is still produced separately.
- Ruff passes; **96 Python files** formatted. Strict mypy passes **42 source files**. Individual core gates: detector **100%**, policy **100%**, cost **99%**. Actionlint and all **241 local Markdown targets/anchors** pass; wheel/source builds and Twine strict metadata checks pass.
- **All eight [final implementation CI jobs passed](https://github.com/MrMithun101/idlestop/actions/runs/47752937877)** on `985a2db01b405fb13fc8d8b2520bf3d81ccfb3fa`: Python 3.9–3.12, quality, rootless acceptance, installed-wheel acceptance and operator examples.
- Actual **systemd 255 (255.4-1ubuntu8.19)** validated the adapted user unit. Two real mock foreground runs exited cleanly on SIGTERM, removed pidfiles, recorded two startup-grace reapplications with zero initial qualification, rejected enforcing and terminate configs, and withheld a synthetic invalid field value from error output. A user bus was available on that runner; no service was installed/enabled. The initial status may show network warm-up rather than grace, so the verifier checks the audit event instead of assuming a status reason. Existing detector/scenario tests cover the grace window itself.
- Actual **logrotate 3.22.0** ran as a non-root container user with external networking disabled. Append/rotate/append, in-flight old-writer preservation, old follower/new reader behavior, mode 0600 and unchanged database inode/config/pid markers passed. The Mac manual-rename path independently passed the same boundaries.
- Official **promtool 3.16.0** passed all **five rules and seven synthetic cases** both locally (Darwin arm64, release checksum verified) and in the existing Linux rootless image. Cases cover fresh/priced, stale, unknown telemetry, unpriced omission, scrape failure, missing health families and counter/epoch reset. The raw reset-window increase is extrapolated to 3.75 requests while guarded cross-epoch rates are withheld.
- An ordinary development wheel installed at `/usr/local/lib/python3.12/site-packages/idlestop` ran as UID **10001**, with external runtime network/capabilities disabled. Installed-file hashes matched the reviewed wheel, the new bundled demo yielded exact zero machine totals, and the existing literal README quickstarts passed with explicitly synthetic GPU/provider prerequisites.
- The real isolated Prometheus scrape still passed: `up=1`, synthetic GPU utilization 75%, ten observed idle seconds, priced waste `10 × $2 / 3600`, zero accepted stops and unchanged counters after scrape. No physical GPU/provider result is implied.
- Packaging inspection found the new scenario in the wheel and all example/config/test/verifier files in the source archive. Phase 7 remains unpublished. Exact tool/run outputs, issue closure records and verification metadata are in [phase-7.json](../benchmarks/phase-7.json).

To repeat the Python checks:

```sh
ruff check src tests scripts
ruff format --check src tests scripts
mypy --strict src/
pytest --cov=idlestop --cov-report=term-missing
python -m build
python -m twine check --strict dist/*
```

No new Python tests duplicate documentation strings. New assertions exercise workload hand-offs or real tool/process/file boundaries. Mac daemon tests require the same process-identity permissions used in earlier phases; missing sandbox access is not treated as a product test pass.

## Decisions made

- [D-063: explicit Phase 7 scope and unpublished development version](../../DECISIONS.md#d-063-phase-7-completes-the-four-bounded-starter-issues)
- [D-064: opt-in operator examples, real tools and conservative unknown handling](../../DECISIONS.md#d-064-operator-examples-stay-opt-in-and-preserve-unknowns)

The four selected GitHub issues are closed as completed. No issue comments/messages, new provider adapters, package uploads or production service changes were needed. No source behavior was weakened to satisfy the examples.

## Known limitations / open questions

- The user unit is a setup example, not an installer or a security boundary. It is verified with systemd 255 and temporary adapted paths; actual VM enable/start/stop, login lifetime and lingering remain operator checks. The unit is intentionally dry-run-only and does not configure credentials or enforcement.
- Rotation does not bound total archive size or install cleanup. Archives are retained uncompressed; the operator must inspect/archive/remove them deliberately. Existing followers require restart after rename. Concurrent old writers may finish in the archive. SQLite retention and live database coordination are separate.
- Query output is an extrapolated observation estimate; omitted series are not zero. Health comes from scrape/persisted freshness/telemetry indicators, not an independent process/provider probe. A removed target needs an expected-target check. Rule outputs intentionally have gaps across unhealthy, unpriced-full-cost or epoch boundaries.
- The current checkout is **0.1.1.dev7**, unpublished. Published TestPyPI **0.1.0** remains unchanged; production PyPI, repository visibility changes and new release tags are outside this phase. Current development package checks use `PACKAGE_SOURCE=local`; original 0.1.0 TestPyPI reproduction uses its pinned release checkout.
- Actual Linux GPU/UID alignment, ntfy phone delivery and a real RunPod enforcement run remain the earlier user-run checklists. No real cloud stop/delete, valuable-data hook or user service installation occurred. Vast remains deferred.
- Existing runtime resource constraints remain unchanged. CI repeated the notification/provider/diagnosis/observability RSS smokes, but this phase does not claim a fresh 30-minute CPU measurement. Transient SDK helpers and the separate long-lived exporter/Prometheus retain the disclosed combined-memory limits.
- Local Docker had previously become unresponsive after disk exhaustion; the real rootless Linux evidence comes from fresh GitHub runners. A full-host-disk error also interrupted the final handoff write; only this phase's downloaded promtool archive/executable were removed after validation to recover space. No unrelated local images, containers or services were deleted/restarted for this phase.

All Phase 7 scope choices are resolved. **Work stops here with this Phase Report before Phase 8.**

## Approval record

Mithun approved Phase 7 and requested Phase 8 in chat on 2026-12-07, with small, frequent commits and a Phase Report before any Phase 9 work.
