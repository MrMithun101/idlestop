# Phase 9 report — safety and reliability audit

Date: 2026-12-07. **Phase 9 completes the approved focused audit in unpublished `0.1.1.dev9`.** [D-068](../../DECISIONS.md#d-068-phase-9-audits-safety-and-reliability-before-another-release) records the scope. All cloud operations and credentials in verification are synthetic. No package upload or live cloud action occurred. Phase 10 has not started.

## What was built

- **Strict assigned inventory at the shared enforcement boundary.** Python treats `True` and `1.0` as equal to `1`; either could previously match one visible GPU when a malformed count reached the common gate. Supplied counts now require a positive integer, including when full UUIDs are declared. Missing counts retain the approved independent-declaration fallback. Regression tests cover the gate and actual enforcement flow, with no warning, action or savings on invalid counts.
- **Consistent GPU evidence across consumers.** Doctor, NOOP, detector, diagnosis and attribution share finite utilization/memory and complete unique observed-inventory validation. Missing/invalid memory, nonfinite values and boolean measurements cannot become valid idle evidence. Real setup checks with configured keep-alives require both GPU-owner and host-process visibility before a NOOP hook; mock doctor stays synthetic. Setup still does not require idle load or a warmed network window and cannot authorize a future action.
- **Byte-level hook redaction.** A known credential longer than the capture window could expose its prefix when truncation cut a UTF-8 character before decoding. Redaction now runs on captured bytes before decoding/display limits. Real harmless subprocess tests verify stdout and stderr; existing bounded capture, failure, timeout, cancellation and background-child safeguards remain.
- **Fail-closed GCP disk evidence.** Missing disk lists, malformed entries and unknown types can no longer bypass the Local SSD guard. The documented per-disk PERSISTENT default remains supported. Actual cloud permissions/storage still need live acceptance.
- **Approved three-second body-reading budgets.** Provider JSON, GCP auth and Slack validation retain their byte/inactivity limits and now check elapsed body progress between chunks and at final EOF. Slow acknowledgements fail categorically; a dispatched provider request remains delivery unknown, with state rechecked before any permitted retry. An intercepted Vast timeout reconciles without duplicate PUT. Discord/ntfy do not acquire a body wait.
- **Reliable verification tooling.** Benchmark version reporting separates loaded source from stale installed metadata and labels the requested duration accurately. An existing process-group test now waits up to two seconds for observed child termination/zombie state after SIGKILL; it still fails if the child keeps executing. This corrects the race observed in intermediate rootless CI without changing production hook behavior.

The audit covered enforcement warning/hook/dispatch/retry boundaries, provider identity/inventory/storage checks, acknowledgement handling, hook privacy, local process controls/cleanup, and observation consumers. Existing idle qualification, cancellation windows, termination acknowledgement, pricing/history, report schema, exporter API and database schema retain their approved policies. This is a focused regression audit, not a claim of complete security certification or live provider acceptance.

## Files added or changed

| Files | Purpose |
| --- | --- |
| `src/idlestop/providers/select.py` | Strict shared assigned-count validation |
| `src/idlestop/gpu/base.py`, `detector.py`, `diagnose.py`, `cli.py`, `testflow.py` | Shared evidence checks, setup/keep-alive guards and observation consistency |
| `src/idlestop/hooks.py` | Redact byte captures before decoding |
| `src/idlestop/providers/gcp.py` | Disk evidence validation and bounded auth response reads |
| `src/idlestop/network.py`, `providers/base.py`, `notify/base.py` | Shared elapsed/size body reader and categorical failure mapping |
| `scripts/benchmark.py` | Source-versus-metadata provenance and actual duration labels |
| `tests/unit/test_{provider_selection,enforcement,detector,testflow,phase3_cli,gcp,http_body_budget,vast,diagnose,attribution}.py` | New negative/boundary/positive regressions |
| `tests/integration/test_hooks.py` | Real UTF-8 capture regressions and bounded observable child-exit assertion |
| `pyproject.toml`, `src/idlestop/__init__.py`, `README.md`, `CHANGELOG.md` | Unpublished version and current development behavior |
| `DECISIONS.md`, `docs/{providers,notifications,safety,releasing,manual-vast-check}.md` | Approved choices, exact limits and updated checklist version |
| Phase 8 approval record, this report and Phase 9 benchmark evidence | Approval, measurements, provenance and handoff |

## How to try it

From the authenticated checkout:

```sh
python -m pip install -e '.[dev]'
idlestop --version
idlestop doctor --mock active_training
idlestop demo forgotten_jupyter --seconds 0 --price 2
pytest -q tests/unit/test_http_body_budget.py tests/unit/test_provider_selection.py tests/unit/test_testflow.py tests/integration/test_hooks.py
python scripts/check_vast_memory.py
```

Expect `0.1.1.dev9`. These commands use offline/synthetic verification; test hooks are harmless subprocesses and HTTP is intercepted. Real `test-stop` still runs the user's actual configured hook. To evaluate hardware/providers, use the existing [RunPod](../manual-runpod-check.md) or [Vast](../manual-vast-check.md) checklist on a disposable instance; those live checks remain pending.

Repeat the full verification:

```sh
ruff check src tests scripts
ruff format --check src tests scripts
mypy --strict src/
pytest --cov=idlestop --cov-report=term-missing --cov-report=xml
coverage report --include='src/idlestop/detector.py,src/idlestop/policy.py,src/idlestop/cost.py' --fail-under=85
python scripts/check_notification_memory.py
python scripts/check_provider_memory.py
python scripts/check_vast_memory.py
python scripts/check_diagnosis_memory.py
python scripts/check_observability_memory.py
python scripts/benchmark.py --seconds 1800 --output /tmp/idlestop-resource-check.json
python -m build
python -m twine check --strict dist/*
```

The timed benchmark takes thirty real minutes and uses a fresh temporary home, actual CLI process, real clock, normal ten-second sampling and one synthetic GPU. Shorter runs explicitly report that they do not qualify as thirty-minute measurements. Mac lifecycle checks require the normal process-identity access used by daemon locking.

## Test results

Actual final local Python 3.12.5 summary:

```text
Required test coverage of 75.0% reached. Total coverage: 92.23%
============================= 606 passed in 50.46s =============================
```

- **53 added test cases** over Phase 8. Targeted negative experiments reproduced count coercion, unknown setup/host visibility, UTF-8 prefix exposure, GCP disk acceptance, body trickles and observer inconsistency before repairs. Positive boundary cases preserve valid bodies, documented disk defaults and NOOP setup without idle/network qualification.
- Ruff passes with **101 Python files** formatted; strict mypy passes **43 source files**. All **266 local Markdown targets/anchors** pass; default configuration and report/checklist command blocks validate. Coverage is **100%** for detector, policy, Vast, shared GPU models/validation and network/body reader; cost is **99%**.
- All eight [final runtime CI jobs passed](https://github.com/MrMithun101/idlestop/actions/runs/47762715861) on `4c9e15f7059bacc326881863edff40916b170f64`: Python 3.9–3.12, quality, actual rootless container, installed-wheel acceptance and operator examples. Each Python version passes 606 tests. Linux coverage ranges from 93.46% to 93.53%; the rootless suite passes 606 tests in 31.55 seconds.
- The ordinary wheel runs as UID **10001** from `/usr/local/lib/python3.12/site-packages/idlestop`, with reviewed-file hashes checked and external runtime networking/capabilities disabled. Existing literal README quickstarts, bundled demos, startup wrapper and actual daemon/Vast path pass with synthetic prerequisites. Local and CI wheel SHA-256 match: `5a1cd26033a376fad9ab6c96a816c66026cec7eedcb8d9395dcf12a1f7e019f5`.
- Intermediate run `47761742029` exposed the existing immediate-child-state assertion race (601 passed, one failed). The bounded observable-exit fix is included in the successful 606-test runtime run. No failed test was skipped or converted into an unconditional pass.
- Wheel/source builds and Twine strict checks pass. All resource smokes pass locally and in rootless Linux. Real logrotate, isolated Prometheus/promtool and guarded systemd analyzer/lifecycle checks also pass in CI. No local Docker service was restarted and no unrelated image cleanup occurred.

## Resource measurements and provenance

Both actual CLI runs exited normally with CPU below 1% of one core and peak RSS below 60,000,000 bytes:

| Run and exact launch revision | Actual duration | CPU, one core | Peak RSS |
| --- | ---: | ---: | ---: |
| Earlier audit checkpoint `52b14ca1e959aaa71b342504bcaf03c9a2778f43` | 1800.68 seconds | 0.0331% | 43,106,304 bytes |
| Final runtime `4c9e15f7059bacc326881863edff40916b170f64` | 600.64 seconds | 0.0598% | 42,614,784 bytes |

The first qualifies as thirty real minutes; the second explicitly does not. The longer checkpoint precedes later observer/body/setup repairs, so it is **not a thirty-minute measurement of the final revision**. The final runtime has a separate ten-minute observation plus the configured RSS smokes below. Both use the real clock, ordinary CLI startup, normal ten-second sampling, default diagnosis and one synthetic GPU, without configured notification channels or a live provider. CPU time includes startup/shutdown and excludes the external benchmark sampler. These are workload-specific observations, not a worst-case resource guarantee.

The [final tooling commit's eight CI jobs also passed](https://github.com/MrMithun101/idlestop/actions/runs/47763242954) on `62b015752b6bf2f44e32781223c6a6fa872b2ab3`. Only a benchmark progress label changed after the final-runtime launch; `src/idlestop` is identical. The [aggregate evidence](../benchmarks/phase-9.json), [raw thirty-minute checkpoint trace](../benchmarks/phase-9-checkpoint-30min.json) and [raw ten-minute final-runtime trace](../benchmarks/phase-9-final-10min.json) preserve durations, revisions and individual RSS observations. Benchmark metadata is now distinguished from loaded source version; a separate one-second experiment with deliberately stale metadata confirmed the source remains `0.1.1.dev9`.

All five final-code local RSS smokes remain below the 60,000,000-byte resident monitor limit:

| Smoke | Local monitor peak | Linux monitor peak |
| --- | ---: | ---: |
| Configured notification HTTP | 54,476,800 bytes | 52,760,576 bytes |
| CLI/TLS with isolated provider helpers | 54,673,408 bytes | 52,420,608 bytes |
| Actual daemon/Vast adapter | 54,116,352 bytes | 52,891,648 bytes |
| Diagnosis | 44,482,560 bytes | 42,627,072 bytes |
| Attribution monitor | 48,840,704 bytes | 48,750,592 bytes |

Helpers/exporter remain separately disclosed: local AWS parent-plus-helper upper bound **131,284,992 bytes**, GCP **101,515,264 bytes**, monitor-plus-exporter **94,896,128 bytes**. Linux equivalents are **116,613,120**, **104,742,912** and **97,329,152 bytes**. These sums use separate high-water marks; they are not measured simultaneous PSS and can exceed 60 MB under the previously approved interpretation. Short RSS smokes do not establish long-duration CPU compliance or worst-case behavior for every GPU/process count.

## Decisions made

- [D-068: explicit audit scope and unpublished development version](../../DECISIONS.md#d-068-phase-9-audits-safety-and-reliability-before-another-release)
- [D-069: repair confirmed safety/privacy/verification failures](../../DECISIONS.md#d-069-repair-confirmed-failures-at-existing-safety-boundaries)
- [D-070: user-approved elapsed body budgets with explicit limits](../../DECISIONS.md#d-070-bound-response-body-progress-alongside-inactivity-timeouts)

## Known limitations / open questions

- Live GPU/NVML, Linux PID/UID namespace alignment, provider permissions, cloud shutdown/restart, persistence, notifications and actual billing remain user-run acceptance. No mocked result establishes those facts; approving this phase does not complete those observations.
- Body budgets check between decoded chunks and at EOF. They do not interrupt DNS, headers, decoding or a socket read in progress and are not hard total HTTP deadlines. A valid slow body can fail. Provider timeout delivery remains unknown; Slack timeout has no automatic resend.
- Arbitrary hook output can contain unrecognized secrets. Detached sessions and code outside the hook process group remain outside cleanup guarantees. Signals are requests; the verification waits for the observed child exit, while production hook failure/timeout remains failure.
- Locks coordinate a single home, not every monitor targeting the same instance. Keep one enforcing monitor per action target. The initial provider check remains fail-closed and requires setup repair/restart after failure; no new automatic initial-check retry policy was added.
- GCP requires explicit valid disk-list evidence, with the documented per-disk PERSISTENT default supported. Familiar-looking malformed provider data is withheld rather than coerced. Existing conservative Vast lifecycle/identity limitations remain.
- Resource results describe the stated workloads/platforms and exact commits, not every possible GPU count, owner list, hook or network response. Configured helper/exporter aggregate memory can exceed the monitor budget as disclosed above. Final-runtime ten-minute CPU observation remains distinct from the earlier thirty-minute checkpoint.
- The private repository and unpublished development checkout remain in scope. Existing TestPyPI 0.1.0 artifacts are unchanged; no package upload, production release, visibility change, real cloud action or Phase 10 work occurred.

All Phase 9 choices are resolved. Fourteen small phase commits, including the approval record and this handoff, follow the approved Phase 8 baseline. **Work stops with this Phase Report before Phase 10.**

## Approval record

Mithun approved Phase 9 and requested Phase 10 in chat on 2026-12-07, with small, frequent commits and a Phase Report before any Phase 11 work. Phase 10 scope needs a separate choice because the original specification ends at Phase 6.
