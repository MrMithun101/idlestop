# Phase 1 report — detection and dry run

Date: 2026-12-06. **Phase 1 complete: automated checks and both 30-minute mock resource runs passed.** Real-GPU checks remain manual, as planned. Phase 2 has not started.

## What was built

- Installable Python 3.9+ package using hatchling and the specified `src/` layout; version `0.1.0.dev1`.
- Strict YAML configuration, duration parsing, environment-variable references for notification secrets, and injectable real/fake clocks.
- NVML telemetry, initialization-only SMI fallback, Linux `/proc` host sampling, explicit unknown/error handling, and container PID degradation.
- Deterministic mock replay and all ten required scenarios. Tests include spiky-workload offsets and an exact 25% one-second signal average.
- Explainable rolling detector and the ACTIVE/IDLE dry-run policy. No enforcement, hook, notification, or provider API can execute in this phase.
- Versioned SQLite WAL storage, machine/per-GPU minute summaries, daily database retention, durable acknowledged controls, persistent pause deadlines, and JSONL event mirroring.
- Background/foreground daemon with lifetime locking, PID creation checks, Linux pidfds where available, container PID 1 support, bounded telemetry-error backoff, and graceful signal cleanup.
- CLI: init, start, stop, status, pause, resume, logs, demo, basic doctor, and version. Every command accepts a home override; enforcement/termination requests are rejected.
- Python 3.9–3.12 CI, strict typing/lint/format checks, package builds, coverage gates, and non-root offline container tests.

## Files added or changed

| Files | Purpose |
| --- | --- |
| `pyproject.toml`, `.gitignore`, `.dockerignore` | Packaging, dependencies, development tooling, clean build context |
| `src/idlestop/__init__.py`, `__main__.py`, `py.typed` | Version, module entry point, typed package marker |
| `src/idlestop/config.py`, `clock.py` | Validation, home resolution, safe config creation, deterministic time |
| `src/idlestop/gpu/base.py`, `nvml.py`, `smi.py`, `select.py`, `mock.py`, `__init__.py` | Typed samples, collection health, GPU adapters and deterministic replay |
| `src/idlestop/data/scenarios/*.yaml` | Ten bundled scenarios from the specification |
| `src/idlestop/host.py`, `detector.py`, `policy.py` | Host measurements, idle rules, dry-run state transitions |
| `src/idlestop/storage.py`, `daemon.py`, `cli.py` | Persistence, controls, ordinary background process, commands |
| `tests/conftest.py`, `tests/unit/test_{config,detector,backends,storage,daemon,cli}.py` | Shared samples, unit/CLI/edge/failure tests |
| `tests/scenarios/test_replays.py`, `tests/integration/test_process.py` | Required workloads and real subprocess lifecycle tests |
| `tests/integration/Dockerfile`, `.github/workflows/ci.yml` | Non-root offline container and Python compatibility checks |
| `scripts/benchmark.py`, `docs/benchmarks/phase-1-{linux,macos,final-startup}.json` | Real-time daemon measurements and archived evidence |
| `README.md`, `DECISIONS.md`, `docs/phase-0-plan.md` | Usage, approved choices, implementation decisions |
| `docs/configuration.md`, `docs/manual-gpu-check.md`, this report | Defaults, hardware validation checklist, phase evidence |

`gpu/select.py` is a small addition to the specified layout: it centralizes the rule that only NVML initialization failure can choose SMI. `scripts/benchmark.py` keeps resource instrumentation outside the daemon. No future-phase placeholder implementation was added.

## How to try it

From the local checkout:

```sh
cd /Users/mithunselvananthan/Documents/ChatGPT/idlestop
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
idlestop demo
```

Default demo: **31.67 real seconds**, observed on this Mac. The forgotten GPU reaches IDLE at **149.83 simulated minutes** (about 30 minutes after training finishes). The demo makes no disk-state, network, hook, or provider calls.

For an isolated real-time background mock run:

```sh
idlestop init --yes --home /tmp/idlestop-phase1-trial
idlestop doctor --mock active_training --home /tmp/idlestop-phase1-trial
idlestop start --mock active_training --home /tmp/idlestop-phase1-trial
idlestop status --json --home /tmp/idlestop-phase1-trial
idlestop pause 2h --home /tmp/idlestop-phase1-trial
idlestop resume --home /tmp/idlestop-phase1-trial
idlestop logs --home /tmp/idlestop-phase1-trial
idlestop stop --home /tmp/idlestop-phase1-trial
```

The init command refuses to overwrite an existing config. Pause/resume are queued and applied at the next sample. `start --mock` runs at normal real-time cadence; it does not fast-forward.

For checks:

```sh
python -m pip install -e '.[dev]'
ruff check src tests scripts
ruff format --check src tests scripts
mypy --strict src/
pytest --cov=idlestop --cov-report=term-missing --cov-report=xml
python -m build
```

Rootless runtime validation (dependencies are downloaded during build, then runtime networking is disabled):

```sh
docker build -f tests/integration/Dockerfile -t idlestop-test .
docker run --rm --network none --cap-drop ALL --security-opt no-new-privileges idlestop-test
```

## Test results

Actual final local Python 3.12.5 summary:

```text
Required test coverage of 75.0% reached. Total coverage: 86.32%
104 passed in 18.82s
```

| Check | Result |
| --- | --- |
| Python 3.9–3.12 (Linux, hosted CI) | 104 tests passed on each version |
| Python 3.12.5 (Mac), coverage enabled | 104 passed in 18.82s |
| Local Mac 3.9/3.10/3.11 matrix before the final race regression | 103 passed each; new migration/process regression also passed on 3.9 |
| Non-root container, UID 10001, no network/capabilities | 104 tests passed in current hosted CI; 103 passed locally before the final regression |
| `detector.py` / `policy.py` coverage | 100% / 100%, including branches |
| Overall coverage | 86.32%, above the 75% gate |
| Ruff lint/format and `mypy --strict src/` | Passed |
| Wheel + source distribution | Built; wheel contains all ten scenarios and `py.typed` |
| Fresh Mac `pip install -e .` | Passed; installed CLI version/demo work |
| Default Mac demo | Completed in 31.67s, below one minute |
| Actual container PID 1 daemon | Status correctly reported running with pid 1; SIGTERM shutdown succeeded |
| [GitHub CI](https://github.com/MrMithun101/idlestop/actions/runs/47676839459) | All six jobs passed on the corrected runner |

The first CI run failed because Ubuntu 26.04 did not provide Python 3.9; CI is now pinned to officially supported Ubuntu 24.04 (D-023). A later run exposed concurrent first-time database initialization between daemon and readiness reader. Schema inspection/migration now occurs in one transaction, with bounded WAL setup retries and a deterministic concurrency regression test (D-026). All six current CI jobs pass.

## Resource measurements

Both long runs completed **30 real minutes**, using the actual foreground CLI daemon, RealClock, default ten-second sampling, one mock GPU, and `training_then_forgotten`. Peak memory includes CLI imports/startup. CPU is the child's own user + system CPU divided by real elapsed time, expressed as a percentage of one core.

| Environment | Elapsed | CPU time | Average CPU / one core | Peak RSS | Steady mean RSS | Budget |
| --- | --- | --- | --- | --- | --- | --- |
| Non-root offline Linux container, Python 3.12.16, aarch64 | 1800.84s | 1.8834s | **0.1046%** | **38.654 MB** | 38.651 MB | Pass |
| Mac development baseline, Python 3.12.5, arm64 | 1800.28s | 0.8279s | **0.0460%** | **40.993 MB** | 11.489 MB | Pass |

Limits are strict: less than **1% of one CPU core** on average and less than **60,000,000 bytes** peak RSS. MB above is decimal. Peak RSS uses the larger of the child process-reported high-water mark and all sampled RSS readings: Linux's sampled high-water mark was slightly higher, so the reported value uses that conservative measurement. Raw process-reported values remain preserved.

Raw evidence includes every RSS sample, platform, Python version, dependency versions, duration, measurement method, and source provenance:

- [Linux 30-minute run](../benchmarks/phase-1-linux.json)
- [Mac 30-minute development baseline](../benchmarks/phase-1-macos.json)
- [Final initialization startup check](../benchmarks/phase-1-final-startup.json)

The long runs began before the final D-026 startup serialization fix; the Linux runtime matches source `c9002aa`. The sampling loop is unchanged by that initialization fix. A separate **2.33-second startup-only check of final source `25bf115`** peaked at **40.780 MB** on Mac. That short check is **not eligible for a 30-minute CPU-budget claim**; its raw `qualifies_as_30_minute_measurement` is false. Final initialization correctness is also covered by the concurrent-start regression and current CI.

These measurements establish the mock-runtime budget in the listed environments. They do not measure physical NVIDIA drivers, SMI subprocess overhead, large GPU counts, every policy state, or every custom sampling/regex configuration. The Linux run used UID 10001 with runtime networking disabled and all Linux capabilities dropped; neither run used systemd.

Reproduce on Mac/Linux from an installed checkout:

```sh
python scripts/benchmark.py --seconds 1800 --output /tmp/idlestop-resource-results.json
```

To measure the non-root container built above (the result summary prints to stdout):

```sh
docker run --rm --network none --cap-drop ALL --security-opt no-new-privileges idlestop-test python scripts/benchmark.py --seconds 1800 --output /tmp/idlestop-resource-results.json
```

## Decisions made

Mithun approved the Phase 0 recommendations before implementation. The [decision log](../../DECISIONS.md) records:

- [D-003–D-008](../../DECISIONS.md#d-003-keep-separate-sampling-detection-policy-and-effects): module separation, explicit collection health/units, all-GPU idle rule, gap tolerance, keep-alives, and grace/pause resets.
- [D-009](../../DECISIONS.md#d-009-dry-run-is-the-default-and-phase-1-cannot-enforce): dry-run default and explicit rejection of enforcement in Phase 1.
- [D-013–D-014](../../DECISIONS.md#d-013-reuse-sqlite-for-daemon-control): durable SQLite controls and minute summaries.
- [D-016–D-018](../../DECISIONS.md#d-016-missing-container-process-details-degrade-safely): container visibility, environment-variable references, and network consent.
- [D-020](../../DECISIONS.md#d-020-phase-scenarios-match-the-capabilities-implemented-so-far): Phase 1 dry-run assertions; enforced outcomes and findings wait for Phases 3/4.
- [D-023](../../DECISIONS.md#d-023-keep-python-39-compatibility-reproducible-in-ci): compatible dependency series and pinned CI runner.
- [D-024](../../DECISIONS.md#d-024-nvml-first-smi-only-after-initialization-failure): collector fallback boundary, with exact official NVIDIA sources also linked in code comments.
- [D-025](../../DECISIONS.md#d-025-keep-real-time-runtime-evidence-separate-from-accelerated-scenarios): accelerated behavior tests versus real-time runtime measurements.
- [D-026](../../DECISIONS.md#d-026-serialize-first-time-schema-checks-with-migrations): atomic schema initialization and bounded WAL contention retries.

## Known limitations and manual checks

- Physical NVIDIA hardware, driver-specific SMI field support, and container GPU PID visibility still need your [manual GPU checklist](../manual-gpu-check.md). Mocked bindings and a GPU-less container do not establish real-driver compatibility.
- Only visible GPUs are monitored. Complete physical-host coverage is unverified, especially inside containers; future enforcement must independently gate on that coverage.
- Ten-second instantaneous sampling can miss short between-sample work. The required spiky scenario passes all tested offsets and one-second replay; this is not a universal workload guarantee.
- Runtime budgets here cover one mock GPU at default cadence, not every GPU count, configured regex, NVML driver, or SMI subprocess. Custom sampling intervals can increase overhead.
- SQLite retention is implemented; the JSONL audit file is append-only and needs operational rotation for very long-running deployments. Crash recovery can repeat a line with the same event ID.
- CLI code executed only in subprocesses is not included in the local coverage instrumentation; integration tests still verify its behavior. Overall coverage and pure safety-core gates pass.
- This desktop environment marks editable-install `.pth` files hidden between tool invocations, causing Python to skip them. The fresh Mac install check cleared the local virtualenv flag before verifying the installed CLI. Clean Linux pip installs and GitHub CI work without that environment-specific step.
- `report`, price tables/cost accounting, notifications, full provider detection/credentials, cancel/test-stop, enforcement/hooks, diagnosis, and exporter are intentionally reserved for later approved phases. No TestPyPI/PyPI publication occurred.

## Phase boundary

Phase 1 was approved by Mithun on 2026-12-06, with authorization to begin Phase 2. The implementation, tests, documentation, and measurement evidence below remain the Phase 1 record. Follow the real-GPU checklist when a suitable machine is available; no hardware success is claimed from mocks.
