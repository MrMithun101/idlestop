# Phase 2 report — costs, reports, notifications

Date: 2026-12-06. **Phase 2 implementation and automated verification are complete. Real-GPU ntfy phone delivery remains pending your manual acceptance test.** You explicitly chose mocked verification now and a user-run live checklist ([D-027](../../DECISIONS.md#d-027-phase-2-scope-and-live-acceptance-boundary)). Phase 3 has not started.

## What was built

- Offline price catalog with eight specific RunPod GPU/model estimates, official source links, verification dates, conservative matching, multi-GPU sums, and explicit unknown prices. No runtime pricing fetch or borrowed AWS/GCP price.
- Decimal cost math, whole-machine CLI/config price overrides, exact rounding, observed idle waste, and hypothetical savings after the recorded cancel window. Actual saved dollars remain zero because this version cannot stop a machine.
- Transactional schema 2 migration, immutable per-period price/provenance snapshots, observed endpoint checkpoints, and restart recovery that excludes unobserved downtime. Legacy prices remain unknown.
- Human/JSON reports for local-midnight today, trailing 168-hour week, and all retained history, including the five largest periods. Explicit report overrides are labeled what-if calculations and leave history untouched.
- Opt-in Slack, Discord, and ntfy clients; bounded asynchronous delivery; persistent per-channel cooldowns and per-period attempt deduplication; categorical errors and secret-safe logging.
- Init wizard for price and notification environment-variable names, config-before-test persistence, and explicit `doctor --test-notification`. Ordinary doctor and the accelerated demo remain offline. The daemon uses configured dry-run channels.
- Cost-aware status/demo output, per-run `start --price`, exact scenario assertions, Python 3.9 compatibility constraints, cost coverage gate, and a fully HTTP-mocked configured-notification RSS gate.
- Development version `0.1.0.dev2`, packaged wheel/source distribution, setup guides, and the [real-GPU ntfy acceptance checklist](../notifications.md#manual-real-gpu-ntfy-checklist).

No enforcement, hook execution, provider stop API, `test-stop`, or package publication was added.

## Files added or changed

| Files | Purpose |
| --- | --- |
| `src/idlestop/cost.py`, `data/prices.yaml` | Sourced offline rates, provenance, Decimal arithmetic and future savings-cap helper |
| `src/idlestop/reporting.py` | Time-window selection, clipped totals, JSON contract and largest periods |
| `src/idlestop/storage.py` | Schema 2 migration, snapshot/checkpoint persistence, notification attempts and cooldowns |
| `src/idlestop/notify/{__init__,base,slack,discord,ntfy}.py` | API payloads, validation, safe outcomes and bounded background dispatcher |
| `src/idlestop/config.py`, `daemon.py`, `cli.py` | Notification settings, run accounting, reports, wizard, test command and dollar display |
| `src/idlestop/__init__.py`, `pyproject.toml` | Development version, dependency compatibility and HTTP mocking dependency |
| `tests/unit/test_{cost,reporting,notify,config,cli}.py` | Math, migration/windows, API contracts, secret handling and command regressions |
| `tests/scenarios/test_cost_reports.py`, `tests/integration/test_phase2.py` | Exact daemon/SQLite scenario totals and mocked command/notification flows |
| `.github/workflows/ci.yml`, `scripts/check_notification_memory.py` | Cost coverage and full-CLI/TLS-construction notification RSS checks |
| `docs/benchmarks/phase-2-notification-memory*.json` | Mac mocked-notification memory evidence |
| `README.md`, `DECISIONS.md`, `docs/configuration.md`, `docs/manual-gpu-check.md` | Current scope, decisions, settings and hardware-check pointers |
| `docs/costs.md`, `docs/notifications.md`, this report | Reporting contract, setup, manual acceptance and phase evidence |

`reporting.py` keeps window/formatting logic reusable by status. Notification memory instrumentation stays outside production code. Commits remain separated by pricing, storage, clients, daemon integration, CLI, checks, and documentation.

## How to try it

From this checkout, with Python 3.9–3.12:

```sh
cd /Users/mithunselvananthan/Documents/ChatGPT/idlestop
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
idlestop --version
idlestop demo --price 2
```

The synthetic $2/hour demo reports **$15.00 estimated qualified-idle waste** and **$14.67 estimated would-have-saved** for the ten-hour replay. `--seconds 0` removes display delays. `idlestop demo --provider runpod --seconds 0` instead uses the dated model estimate; the current A100 SXM 80 GB fixture yields **$16.43 / $16.06**. Both commands remain offline and stop no machine. These estimates are fixture arithmetic, not actual provider billing.

For a fresh isolated home and ordinary real-time mock monitoring:

```sh
idlestop init --yes --price 2 --home /tmp/idlestop-phase2-trial
idlestop start --mock training_then_forgotten --home /tmp/idlestop-phase2-trial
idlestop status --json --home /tmp/idlestop-phase2-trial
idlestop report --today --home /tmp/idlestop-phase2-trial
idlestop report --week --json --home /tmp/idlestop-phase2-trial
idlestop report --all --price 3 --home /tmp/idlestop-phase2-trial
idlestop stop --home /tmp/idlestop-phase2-trial
```

Use a fresh directory: init refuses existing configs. This background replay uses real time, so a quick trial normally has zero qualified idle time. The accelerated demo and automated scenario tests exercise the full history immediately. The example config has no channels and sends nothing. `stop` stops monitoring only.

For actual Linux NVIDIA detection plus ntfy phone delivery, follow the complete [Bash checklist](../notifications.md#manual-real-gpu-ntfy-checklist). It prompts for the real topic without echo/history, configures only its environment-variable name, tests the phone, shortens dry-run detection for the trial, checks dollar reports, and restores defaults. No real topic or webhook belongs in shared commands/logs.

Checks from an installed checkout:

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
```

The RSS check mocks HTTP before sending; it uses synthetic endpoints, ordinary client/TLS construction, and the real notification worker. For rootless offline validation:

```sh
docker build -f tests/integration/Dockerfile -t idlestop-test .
docker run --rm --network none --cap-drop ALL --security-opt no-new-privileges idlestop-test
docker run --rm --network none --cap-drop ALL --security-opt no-new-privileges idlestop-test python scripts/check_notification_memory.py
```

## Test results

Actual final local Python 3.12.5 summary:

```text
Required test coverage of 75.0% reached. Total coverage: 87.72%
190 passed in 27.79s
```

This desktop environment skips editable-install `.pth` files when they receive a hidden filesystem flag between tool calls. The final local suite therefore used `PYTHONPATH=src .venv/bin/python -m pytest --cov=idlestop --cov-report=term-missing --cov-report=xml`. A fresh wheel install was also verified independently; clean Linux CI uses ordinary editable installs successfully.

| Check | Result |
| --- | --- |
| Final Mac Python 3.12.5, coverage enabled | 190 passed; 87.72% overall |
| Local Python 3.9 | 190 passed in 15.74s; strict mypy passed |
| Hosted Linux Python 3.9/3.10/3.11/3.12 | 190 tests passed on every version |
| Detector / policy / cost / reporting coverage | 100% / 100% / 99% / 100%, including branches |
| Ruff lint/format, strict mypy | Passed; 23 typed source files |
| Non-root Linux container, offline and capabilities dropped | All 190 tests and mocked notification RSS gate passed in CI |
| Wheel + source distribution | Built as `0.1.0.dev2`; wheel includes price catalog, ten scenarios and typed marker |
| Fresh wheel environment | Installed CLI and offline sourced-price demo passed |
| Slack / Discord / ntfy | Mocked payload, acknowledgement, error, logging, deduplication and integration tests passed |
| Real GPU + real ntfy phone push | **Pending user-run acceptance; not claimed from mocks** |

[CI run 47682617091](https://github.com/MrMithun101/idlestop/actions/runs/47682617091), on code commit `777b044`, passed all six jobs, including packaging, the four-version coverage matrix, and rootless checks. Documentation commits follow that code verification.

All ten scenarios run through the real daemon with a fake clock, SQLite and a synthetic whole-machine $2/hour snapshot. Dollar assertions use exact strings:

| Scenario | Qualified idle seconds | Estimated waste | Estimated would-have-saved |
| --- | ---: | ---: | ---: |
| `training_then_forgotten` | 27,000 | $15.00 | $14.67 |
| `forgotten_jupyter` | 14,990 | $8.33 | $7.99 |
| `paused` | 8,990 | $4.99 | $4.66 |
| Other seven scenarios | 0 each | $0.00 | $0.00 |

Actual saved dollars are **$0.00 in every scenario**. A busy GPU protects a partly idle machine; idle GPU summaries do not become whole-machine waste. Additional tests cover multi-GPU override multiplication, old/new snapshots, report range clipping and DST, unknown totals, exact half-cent rounding, restart gaps, persistent cooldowns, and no-network defaults.

### Resource evidence

The configured-notification smoke check loads the full CLI, constructs ordinary HTTPX/TLS clients, and sends all three channels through a mocked transport. It does not contact any endpoint.

| Environment | Peak RSS | Limit | Outcome |
| --- | ---: | ---: | --- |
| Final Mac Python 3.12.5 | 49,610,752 bytes | <60,000,000 | Pass |
| Hosted rootless Linux Python 3.12.16 | 51,109,888 bytes | <60,000,000 | Pass |

Raw [final Mac evidence](../benchmarks/phase-2-notification-memory-final.json) and [earlier Mac evidence](../benchmarks/phase-2-notification-memory.json) are committed. Linux evidence is in the rootless job of the linked CI run. All three mocked statuses were `sent`; that means the mocked API contract succeeded, not phone delivery.

These are startup/delivery memory checks, **not fresh 30-minute Phase 2 CPU measurements**. The [Phase 1 report](phase-1.md#resource-measurements) retains its historical 30-minute Mac/Linux mock baselines. Neither those runs nor this smoke check establishes physical NVIDIA/NVML/SMI overhead.

## Decisions made

The [decision log](../../DECISIONS.md) records:

- [D-027](../../DECISIONS.md#d-027-phase-2-scope-and-live-acceptance-boundary): Phase 1 approval, Phase 2 scope, mocked verification now and manual live acceptance later.
- [D-028](../../DECISIONS.md#d-028-preserve-historical-price-snapshots-and-explicit-report-windows): your approved historical prices, explicit what-if override, local-midnight today and trailing 168-hour week.
- [D-029](../../DECISIONS.md#d-029-bundle-sourced-runpod-estimates-without-guessing-other-providers): sourced, dated estimates and unknown unsupported providers/variants.
- [D-030](../../DECISIONS.md#d-030-notifications-use-documented-payloads-and-safe-failure-boundaries): verified API contracts, asynchronous delivery, persistent cooldown/deduplication and secret-safe failures.
- [D-031](../../DECISIONS.md#d-031-bill-observed-qualified-intervals-not-restart-downtime): observed checkpoints, conservative restart accounting and unknown legacy rates.
- [D-032](../../DECISIONS.md#d-032-keep-observed-rental-time-distinct-from-qualified-idle-waste): qualification-window rental versus waste, cancellation assumptions and precise rounding.
- [D-033](../../DECISIONS.md#d-033-json-reports-preserve-provenance-and-distinguish-unknown-from-zero): JSON null versus zero, priced subtotal, money strings and historical provenance.

## Known limitations / open questions

- The specification's live GPU + ntfy acceptance criterion is still pending your checklist. No actual notification was sent by the automated verification, and no phone result is inferred from HTTP acceptance.
- Built-in pricing is limited to eight RunPod model/variant estimates. Actual cloud/region/availability, storage, discounts and bills can differ. Unsupported prices stay unknown; use your actual whole-machine rate when known.
- Reports are estimates at the observation cadence. The final unobserved polling interval and restart downtime are excluded. Legacy Phase 1 periods remain unpriced unless explicitly overridden. “All” includes retained data only.
- Delivery is best-effort: at most one attempt per channel per idle period, with no blind retry after failure/timeout/interruption. A crash after claiming can lose a notification. HTTPX timeouts bound individual inactivity operations, not an absolute request duration; the worker keeps sampling independent.
- This phase supports basic ntfy topic publishing, not authenticated ntfy account/token setup. Environment values must be inherited by the daemon; changing another shell does not update an already running process.
- Physical driver compatibility, SMI overhead, full-host GPU visibility in containers, and short work between samples retain the Phase 1 limitations. The new memory gate is a mocked delivery smoke check, not a fresh long-duration CPU benchmark.
- The JSONL audit file remains append-only and needs operational rotation for long deployments. SQLite retention and bounded cooldown state are implemented.
- Actual savings, enforcement/cancellation, hooks, provider credentials and stopping, and the full provider doctor wait for Phase 3. Diagnosis/exporter/release work remains in later phases. Nothing was published to PyPI or TestPyPI.

No unresolved product choice blocks this Phase Report. The remaining user action is the real-GPU ntfy checklist and phase review. **Work stops here until you approve Phase 3.**

## Approval record

Mithun approved Phase 2 on 2026-12-06 and authorized Phase 3, with frequent commits and a report before Phase 4. The results above remain the historical Phase 2 record. Follow the [Phase 3 report](phase-3.md) for enforcement/provider evidence; real-GPU/phone acceptance is not inferred from this approval.
