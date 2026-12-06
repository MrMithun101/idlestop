# Phase 4 report — light diagnosis

Date: 2026-12-06. **Phase 4 implementation and automated acceptance are complete. Phase 5 has not started.** Mithun approved Phase 3 and authorized this phase in [D-045](../../DECISIONS.md#d-045-phase-4-is-read-only-diagnosis-with-a-report-before-phase-5). Earlier real RunPod/GPU/phone acceptance remains pending; approval and mocks do not establish a live result.

## What was built

- Four explainable findings with plain-English suggestions: a process holding GPU memory while idle; likely CPU-correlated data-loading bottleneck; repeated short bursts consistent with synchronization/small batches; and partial multi-GPU idleness.
- User-approved configurable five-minute evidence rules, valid-coverage requirements, data-loading precedence and bounded streaming accumulation. Unknown intervals, cadence gaps and incomplete windows never become invented observations.
- Linux GPU-owner CPU deltas in percent of one core, process reuse checks, bounded reads and a conservative positive host-PID-view check. Total host CPU cannot substitute for owner CPU. No elevated privileges or new dependency.
- Private SQLite schema 4 windows with numeric evidence, PID/start ticks, fixed program categories, rule snapshots, price provenance and session identity. No diagnosis argv or usernames. Transactional migration/retention preserve existing records without inventing historical findings.
- Findings in text/JSON `report`, using stored evidence only, plus fast offline demo examples. The specified positional demo scenario now works; the previous `--scenario` spelling remains compatible.
- Separate equal-share partial-GPU allocations from recorded prices/counts, requiring verified assigned inventory. Unverified visibility retains time findings, even under a price override. No addition to machine waste/saved/potential totals.
- Approved proportional report-boundary clipping with explicit approximation/source-window labels; grouped findings preserve historical rules/quotes under what-if pricing.
- `0.1.0.dev4`, regression/scenario/privacy tests and an offline rootless diagnosis RSS gate. Diagnosis never supplies eligibility to the detector/policy or requests a hook, notification or provider action. No Phase 5 exporter or Linux-user attribution was added.

Implementation through `3902e34` is split into eleven small commits; final documentation/evidence/report commits follow. The package is unpublished.

## Files added or changed

| Files | Purpose |
| --- | --- |
| `src/idlestop/diagnose.py` | Typed private evidence, bounded windows and four pure rules |
| `src/idlestop/diagnosis_reporting.py` | Finding grouping, proportional range clipping and separate equal-share allocations |
| `src/idlestop/host.py`, `gpu/base.py` | Optional owner CPU/start-time/category evidence with conservative namespace alignment |
| `src/idlestop/gpu/mock.py`, `data/scenarios/spiky_dataloader_bound.yaml` | Explicit synthetic owner CPU, not an inference from fixture host CPU |
| `src/idlestop/config.py` | Validated configurable diagnosis thresholds and disable switch |
| `src/idlestop/storage.py` | Schema 4 migration, private window persistence, read iteration and retention |
| `src/idlestop/daemon.py`, `reporting.py`, `cli.py` | Observation-only collection, independent cost path, historical report/demo display |
| `src/idlestop/__init__.py`, `pyproject.toml` | Development version `0.1.0.dev4` |
| `tests/unit/test_{process_cpu,diagnose,diagnosis_storage,diagnosis_reporting,phase4_cli}.py` | Counter/PID/privacy/threshold/coverage/allocation/JSON/CLI cases |
| `tests/scenarios/test_diagnose_replays.py`, `test_cost_reports.py` | All ten workloads, sampling offsets, exact full-daemon findings/costs |
| `tests/integration/test_diagnosis_daemon.py` | Real daemon/SQLite, restart identity, disable/incomplete-window behavior and real collection path |
| `tests/unit/test_storage.py`, `test_reporting.py` | Current schema expectations with existing accounting regressions |
| `scripts/check_diagnosis_memory.py`, `.github/workflows/ci.yml` | Fully offline actual-daemon/report RSS smoke in rootless CI |
| `docs/benchmarks/phase-4-{macos,linux}.json` | Final-source RSS results with commit/job provenance |
| `README.md`, `docs/{diagnosis,configuration,costs,safety}.md` | Setup, explainable rules, privacy, allocation and JSON contracts |
| `DECISIONS.md`, `docs/reports/phase-3.md`, this report | Explicit choices, historical approval record and required handoff |

`diagnosis_reporting.py` separates historical aggregation from the pure heuristic engine and avoids a storage import cycle. The daemon explicitly excludes historical findings from its routine per-sample cost query. No empty future-phase modules were created.

## How to try it

From this checkout on Mac or Linux:

```sh
cd /Users/mithunselvananthan/Documents/ChatGPT/idlestop
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
idlestop --version
idlestop demo forgotten_jupyter --seconds 0 --price 2
idlestop demo spiky_dataloader_bound --seconds 0 --price 2
idlestop demo multi_gpu_partial --seconds 0 --price 2
idlestop demo --seconds 0 --price 2
```

Use your checkout path on Linux. These commands are offline, create no monitor home, execute no hooks and stop no machine. Prices are explicitly synthetic. Expected positive findings are memory holding, likely data loading and partial GPU idleness. The last command retains the exact **$15.00 estimated waste / $14.67 estimated would-have-saved** regression. The full partial fixture shows **$5.92 separate estimated allocation / $0.00 machine waste**. Short-burst behavior is unit/scenario-tested by withholding owner CPU from the same spiky fixture; no extra required scenario was invented.

For a real-time isolated mock monitor, choose a fresh home (init refuses an existing config):

```sh
idlestop init --yes --provider none --price 2 --home /tmp/idlestop-phase4-trial
idlestop start --mock spiky_dataloader_bound --home /tmp/idlestop-phase4-trial
# Wait at least five real minutes for one complete window.
idlestop report --all --home /tmp/idlestop-phase4-trial
idlestop report --all --json --home /tmp/idlestop-phase4-trial
idlestop stop --home /tmp/idlestop-phase4-trial
```

The accelerated demos are the quickest verification; background mock monitoring intentionally uses real time. For a physical GPU, use a fresh dry-run home and real telemetry, independently verify the owner PID/inventory, observe a complete window, and review [diagnosis limitations](../diagnosis.md). Do not enable enforcement to test a diagnosis. The earlier [RunPod stop checklist](../manual-runpod-check.md) remains separate and pending.

Verification commands:

```sh
ruff check src tests scripts
ruff format --check src tests scripts
mypy --strict src/
pytest --cov=idlestop --cov-report=term-missing --cov-report=xml
coverage report --include='src/idlestop/detector.py' --fail-under=85
coverage report --include='src/idlestop/policy.py' --fail-under=85
coverage report --include='src/idlestop/cost.py' --fail-under=85
python -m build
python scripts/check_diagnosis_memory.py
python scripts/check_notification_memory.py
python scripts/check_provider_memory.py
docker build -f tests/integration/Dockerfile -t idlestop-test .
docker run --rm --network none --cap-drop ALL --security-opt no-new-privileges idlestop-test
docker run --rm --network none --cap-drop ALL --security-opt no-new-privileges idlestop-test python scripts/check_diagnosis_memory.py
```

## Test results

Actual final local Python 3.12.5 summary:

```text
Required test coverage of 75.0% reached. Total coverage: 91.42%
============================= 420 passed in 53.48s =============================
```

| Check | Result |
| --- | --- |
| Final local Python 3.12.5 | 420 passed, 91.42% overall coverage |
| Final local Python 3.9 | 420 passed in 34.07s; strict mypy also passed |
| Hosted Linux Python 3.9/3.10/3.11/3.12 | All tests passed on each version |
| Detector / policy / cost | 100% / 100% / 99%, including branches; ≥85% gates passed |
| Diagnosis rules / diagnosis aggregation / ordinary reporting | 99% / 100% / 100%, including branches |
| Ruff lint/format; strict mypy | Passed, 81 formatted Python files / 40 typed source files |
| Rootless Linux container | UID 10001, runtime network disabled, capabilities dropped; tests and all three RSS gates passed |
| Build + fresh wheel | Unpublished wheel/source archive built; ordinary installed version and all three diagnosis demos passed offline |
| Fresh-wheel regressions | Exact $15.00/$14.67 demo, mock doctor, empty JSON findings, no created home or network passed |
| Config/docs | Documented YAML exactly matches validated `Config()` defaults; local links/anchors checked |
| Physical GPU/container ownership/live provider/phone | Not established by automated tests; user validation remains pending |

[CI run 47701002965](https://github.com/MrMithun101/idlestop/actions/runs/47701002965) passed all six jobs on final implementation commit `3902e34`. Earlier run `47700483920` also passed before the final field-path validation regression test. Documentation/report commits follow runtime verification. The local coverage run used `PYTHONPATH=src .venv/bin/python -m pytest --cov=idlestop --cov-report=term-missing --cov-report=xml` because this desktop environment hides editable `.pth` files between calls; the fresh wheel and ordinary Linux installs worked independently.

All ten scenarios assert expected diagnoses through the real daemon/SQLite/report path while retaining their exact original machine costs. The spiky data-loading finding passes all ten ten-second sampling offsets and a one-second variant. High **host** CPU without owner CPU produces only the GPU-pattern short-burst hypothesis. Notebook memory holding requires sustained per-process allocated memory, not GPU allocation alone. The other seven required workloads produce no findings under these defaults.

Additional checks cover exact rule boundaries, insufficient coverage, gaps/errors, clock/price/inventory changes, fractional window boundaries, PID reuse/counter resets/denied reads, container PID collisions, bounded owner truncation, private serialized fields, schema 1/2/3 migration, retention, report date clipping, unknown-vs-zero allocations, what-if provenance, verified-inventory gates, disabled collection, incomplete shutdown windows and separate restart identities. Earlier enforcement/hook/provider/notification safety regressions remain passing.

## Resource evidence

These are **RSS smoke checks, not a fresh thirty-minute Phase 4 CPU benchmark**. Raw final-source evidence is [Mac](../benchmarks/phase-4-macos.json) and [rootless Linux](../benchmarks/phase-4-linux.json). Both identify measured source `3902e34`; Linux also records CI run/job provenance.

| Peak measurement, bytes | Mac Python 3.12.5 | Rootless Linux Python 3.12.16 |
| --- | ---: | ---: |
| Diagnosis daemon + reports + full CLI imports | 41,222,144 | 42,024,960 |
| Configured three-channel notification daemon | 53,952,512 | 52,105,216 |
| Mock enforce/CLI/TLS resident | 53,051,392 | 52,297,728 |
| AWS SDK helper | 77,791,232 | 64,319,488 |
| GCP auth helper | 47,349,760 | 52,215,808 |
| AWS parent + helper upper bound | 130,842,624 | 116,617,216 |
| GCP parent + helper upper bound | 100,401,152 | 104,513,536 |

All resident rows pass the approved strict **<60,000,000-byte** resident RSS limit. Helper/combined memory explicitly exceeds it transiently under the previously approved [D-039](../../DECISIONS.md#d-039-isolate-the-optional-aws-sdk-from-the-resident-monitor) interpretation. Combined values sum separately measured high-water marks; they are upper bounds, not simultaneous peak samples or PSS. They are not evidence that aggregate memory stays under 60 MB.

The diagnosis smoke uses the actual daemon and reports across three accelerated workloads, records **202 completed windows**, and asserts all three positive scenario findings, **$8.33 machine waste**, **$0.00 accepted-stop forecast**, and the separate **$5.92 partial allocation**. Network is blocked. Notification/provider checks retain real CLI/TLS and SDK/auth construction with mocked responses; no cloud mutation occurs.

The [Phase 1 report](phase-1.md#resource-measurements) retains historical thirty-minute CPU/RSS measurements. They are not fresh proof of Phase 4 CPU cost. Current checks do not establish physical driver overhead, every GPU/owner count, arbitrary hooks/auth plugins or long-duration CPU averages. In particular, no new <1% CPU claim is made from FakeClock throughput.

## Decisions made

- [D-045](../../DECISIONS.md#d-045-phase-4-is-read-only-diagnosis-with-a-report-before-phase-5): Phase 3 approval, read-only Phase 4 authorization and stop-before-Phase-5 boundary.
- [D-046](../../DECISIONS.md#d-046-measure-the-gpu-owners-cpu-without-guessing-container-pid-mappings): owner CPU units, stable identity, conservative host-proc inference and verified official sources.
- [D-047](../../DECISIONS.md#d-047-five-minute-explainable-diagnosis-with-conservative-evidence-gates): your five-minute rules, coverage and precedence choice; verified PyTorch suggestions.
- [D-048](../../DECISIONS.md#d-048-partial-gpu-dollars-are-a-separate-equal-share-allocation): your equal-share allocation choice, separated from all machine totals.
- [D-049](../../DECISIONS.md#d-049-historical-diagnosis-stores-minimal-redacted-evidence): your minimal evidence/privacy choice and deferred Linux-user attribution.
- [D-050](../../DECISIONS.md#d-050-report-overlapping-diagnosis-windows-with-labeled-approximation): your overlap/proration choice and explicit original-window evidence.
- [D-051](../../DECISIONS.md#d-051-verify-the-assigned-inventory-before-allocating-whole-machine-dollars): your verified-inventory requirement for dollars, with no extra cloud calls.

## Known limitations / open questions

- Findings are hypotheses. Low/spiky utilization cannot prove a DataLoader, synchronization or batch-size cause. Profile and benchmark before changing a workload. Sampling aliases faster activity, and a completed-window rule is deliberately slower than an instantaneous hint.
- CPU-owner correlation is unavailable when host PID alignment cannot be positively verified, including ordinary isolated containers. Denied/older `/proc` fields remain unknown. Child-worker CPU is not summed. Driver-reported memory/PID and GPU-only findings can still be useful; full historical commands/users are intentionally unavailable.
- Unverified assigned inventory withholds partial dollars. Equal allocation is not marginal provider pricing, including on heterogeneous machines, and cannot guarantee savings from a smaller instance. What-if prices never bypass inventory verification.
- Reports prorate aggregate boundary evidence approximately; a finding may rely on part of its source window outside the selected range. Full-window memory maxima are not exact subwindow observations. No incomplete or legacy window is fabricated.
- Daily retention bounds persisted history; JSONL still needs operational rotation. Multiple homes targeting one machine are not globally coordinated. Existing provider/request/notification/storage caveats in the Phase 3 report still apply.
- Actual physical GPU/driver/container CPU alignment and live RunPod/phone acceptance remain unverified by this phase. No real provider stop, termination, hook with valuable data or external notification was attempted for Phase 4.
- The RSS checks are representative smoke evidence, not a new long-duration CPU benchmark or all-hardware memory guarantee. Transient SDK helper/combined costs are disclosed separately.
- Vast remains separate Phase 3b. Exporter, Linux-user attribution and release/publishing remain later phases. No PyPI/TestPyPI publication occurred.

All product choices raised in Phase 4 are resolved. **Work stops here before Phase 5 until you approve the next phase.**

## Approval record

Mithun approved Phase 4 on 2026-12-06 and authorized Phase 5, with small, frequent commits and a Phase Report before Phase 6. The results above remain the historical Phase 4 record. This approval does not assert completed physical-GPU, RunPod or phone acceptance.
