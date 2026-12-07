# Phase 8 report — Vast.ai adapter

Date: 2026-12-07. **Phase 8 is complete within the approved mocked scope in unpublished `0.1.1.dev8`: Vast.ai support, official API research, safety tests, documentation and a manual acceptance checklist.** [D-065](../../DECISIONS.md#d-065-phase-8-adds-the-deferred-vastai-adapter) records the scope. No real cloud action or package upload occurred. Phase 9 has not started.

## What was built

- A Vast REST provider pinned to local `CONTAINER_ID`, with default per-instance `CONTAINER_API_KEY` and an explicit configurable environment-variable name. No remote target setting, account-key fallback, key-file lookup, SDK dependency, list/search discovery or alternate host.
- Local-only auto detection requires a valid numeric ID and nonempty `VAST_CONTAINERLABEL`; explicit Vast requires local ID without the label. RunPod retains first priority; Vast local markers precede optional AWS/GCP metadata and Generic fallback. Init and local price-provider resolution use the same rule. No bundled Vast price is inferred.
- Read-only GET preflight checks the matching integer ID, independent assigned `num_gpus` when supplied, and conservative running lifecycle fields. Missing count needs the existing independently verified full UUID declaration; local `GPU_COUNT` is not assignment evidence. Known conflicting/malformed counts block actions.
- Separate PUT stop and DELETE termination, with strict HTTP 200 / boolean-true acknowledgement. Existing warning, real hook, full inventory, fresh observation/control, retry and per-start terminate-acknowledgement gates remain in force. NOOP uses GET only and runs the real configured hook.
- Ambiguous stop retries first recheck the target. Intended stopped state after this adapter's own attempt can reconcile **acceptance without another PUT**, never confirmed shutdown. A 404 after an ambiguous DELETE does not establish deletion. No destroy fallback or invented savings on unknown delivery.
- Secret-safe categorical errors and response handling, including custom credential references in hook redaction for both enforcement and NOOP. Raw provider bodies, Jupyter tokens and returned environment data are not stored/logged.
- Offline full-CLI/actual-daemon memory verification and installed-wheel acceptance in an unprivileged fresh container. The normal release workflow remains an explicit, separate publishing action.

The [provider guide](../providers.md#vastai) cites exact official contracts and a pinned official CLI source. The API reference omits a trailing slash while the official CLI uses one; this adapter follows the CLI and refuses redirects. Read access cannot establish mutation permission. Stop preserves instance data, retains storage charges and releases GPU reservation; restart availability and actual billing need independent live verification.

## Files added or changed

| Files | Purpose |
| --- | --- |
| `src/idlestop/providers/vast.py` | Pinned identity, fixed REST requests, conservative preflight, NOOP and reconciliation |
| `config.py`, `providers/select.py`, `cost.py`, `cli.py`, `daemon.py` under `src/idlestop` | Environment-name config, local discovery/init/pricing integration and enablement within existing gates |
| `src/idlestop/enforcement.py`, `testflow.py` | Custom Vast credential redaction in real hooks |
| `tests/unit/test_vast.py`, `test_provider_selection.py`, `test_start_safety.py` | Contract, identity, discovery, inventory, error/privacy and start-gate tests |
| `tests/integration/test_vast_enforcement.py` | Actual adapter/orchestrator and CLI with intercepted HTTP; real harmless hooks |
| `scripts/check_vast_memory.py`, `prepare_release_check.py`, `verify_installed_release.py`, `.github/workflows/ci.yml` | Offline memory gate and ordinary installed-wheel Vast acceptance |
| `README.md`, `CHANGELOG.md`, `pyproject.toml`, `src/idlestop/__init__.py` | Development version and current feature/release distinction |
| `DECISIONS.md`, `docs/{providers,configuration,safety,usage,releasing,starter-issues}.md` | Approved choices, exact contracts, defaults and scope |
| `docs/manual-vast-check.md` | User-run disposable-container identity, NOOP, hook, cancellation, one stop, console/restart/persistence and restoration checklist |
| This report, `docs/benchmarks/phase-8.json`, Phase 7 approval record | Handoff and verification evidence |

## Try it and verify

From an authenticated development checkout:

```sh
python -m pip install -e '.[dev]'
idlestop --version
idlestop demo forgotten_jupyter --seconds 0 --price 2
idlestop doctor --mock active_training
pytest -q tests/unit/test_vast.py tests/unit/test_provider_selection.py tests/unit/test_start_safety.py tests/integration/test_vast_enforcement.py
python scripts/check_vast_memory.py
```

Expect `0.1.1.dev8`. The demo/doctor are offline. The tests and memory verifier intercept HTTP and use synthetic credentials/telemetry; they do not call Vast. CLI mock telemetry remains forbidden from authorizing real enforcement. The memory verifier uses an explicit internal test injection, blocked socket connections and a strict synthetic transport.

For a real disposable Vast Docker instance, follow **[the complete manual checklist](../manual-vast-check.md)**. It installs the development checkout, verifies runtime identity/storage/rate, tests phone delivery and GET-only NOOP with a harmless real hook, proves early cancellation, then deliberately permits one stop and verifies console state, restart and persistence independently. It never tests destruction. That checklist remains **pending user-run acceptance**.

## Test results

Actual local Python 3.12.5 summary:

```text
Required test coverage of 75.0% reached. Total coverage: 92.00%
============================= 553 passed in 49.12s =============================
```

- **75 additional checks** over Phase 7: 43 Vast unit cases, 30 Vast integration cases and two new selection/config cases. The focused provider/start/CLI suite passes **93 tests**. Coverage: Vast **100%**, detector **100%**, policy **100%**, cost **99%**. The existing scenario checks are included in the full suite.
- Ruff check/format passes **100 Python files**; strict mypy passes **43 source files**. All **257 local Markdown targets/anchors** pass. The full YAML example validates exactly as default `Config`. Every Bash block in the manual checklist passes `bash -n`, and embedded Python parses.
- Contract/privacy checks cover invalid local IDs, pinned identity after environment changes, wrong response ID/shape, malformed/missing counts, transitional state, strict acknowledgements, missing/default/custom credentials, no account-key fallback, no query secrets, redirect refusal, invalid JSON, bounded response size and private debug logging.
- Enforcement checks cover the full warning window, activity/unknown/cancel at each dispatch boundary, late pause drain, assignment changes, real hook success/failure and custom-secret redaction, GET before each retry, three-attempt exhaustion, denied action without retry/savings, timeout reconciliation without duplicate PUT and separately gated termination. CLI checks cover init, doctor, mock doctor and GET-only test-stop in both modes.
- Local full-CLI/actual-daemon Vast RSS smoke: **53,411,840 bytes (53.4 decimal MB)**, below the **60,000,000-byte** monitor budget. It exercises the real action worker and exactly GET, GET, PUT with mocked HTTP and no live network. This short smoke is **not a fresh 30-minute CPU benchmark** or live GPU measurement. No transient Vast SDK helper is needed.
- Wheel/source builds and strict Twine checks pass. The Vast module is in the wheel; the manual checklist is in the source archive. Internal reports/decisions remain excluded from the public source archive. Artifacts are local development builds; no upload/tag/index change occurred.

**All eight [implementation CI jobs passed](https://github.com/MrMithun101/idlestop/actions/runs/47758165743)** on `429053b760838b42223872f37380becfc55f16a1`:

| Check | Actual result |
| --- | --- |
| Linux Python 3.9 | 553 passed in 121.07s; 93.24% coverage |
| Linux Python 3.10 | 553 passed in 102.07s; 93.24% coverage |
| Linux Python 3.11 | 553 passed in 59.10s; 93.26% coverage |
| Linux Python 3.12 | 553 passed in 109.50s; 93.24% coverage |
| Rootless container, external network/capabilities disabled | 553 passed in 44.81s; all five memory smokes, actual logrotate, real isolated Prometheus and promtool checks passed |
| Vast Linux daemon RSS | 52,953,088 bytes (53.0 MB); GET, GET, PUT intercepted; below 60 MB |
| Ordinary installed development wheel | UID 10001; files match reviewed wheel in `/usr/local/lib/python3.12/site-packages/idlestop`; actual daemon/Vast path passes with mocked HTTP and 51,814,400-byte RSS |
| Quality and operator examples | Ruff/mypy/build and actual systemd analyzer/guarded mock lifecycle passed |

Fresh-container acceptance also repeats the existing literal README quickstarts with synthetic prerequisites, bundled demos and startup-wrapper safety checks. It installs the **local development wheel**, without TestPyPI/PyPI upload. The local and CI wheel SHA-256 match: `e178a4fbf42dd67d7ea659df2a476cd2444d0b7960fb618fc543bee3dc665af2`. Exact identifiers, matrix summaries, resident/helper memory disclosures and installed-wheel output are in [phase-8.json](../benchmarks/phase-8.json).

Reproduce the main local checks:

```sh
ruff check src tests scripts
ruff format --check src tests scripts
mypy --strict src/
pytest --cov=idlestop --cov-report=term-missing --cov-report=xml
coverage report --include='src/idlestop/detector.py,src/idlestop/policy.py,src/idlestop/cost.py,src/idlestop/providers/vast.py' --fail-under=85
python scripts/check_vast_memory.py
python -m build
python -m twine check --strict dist/*
```

Mac process-lifecycle/NOOP tests need process-identity access used by the existing lock implementation. The duplicate pytest basename briefly failed CI on `306568e`; the distinct integration module fixes collection without changing product behavior. The passing combined/full-suite results above include that correction.

## Decisions made

- [D-065: explicit Phase 8 scope and unpublished development version](../../DECISIONS.md#d-065-phase-8-adds-the-deferred-vastai-adapter)
- [D-066: local Vast identity, two-marker detection and explicit credential environment](../../DECISIONS.md#d-066-pin-vast-to-local-identity-and-explicit-environment-credentials)
- [D-067: fail-closed requests and conservative acceptance](../../DECISIONS.md#d-067-vast-actions-fail-closed-and-report-acceptance-conservatively)

## Known limitations / open questions

- Live Vast identity/credentials, mutation permission, NVML behavior, instance storage, restart availability, notifications and actual shutdown/billing remain unverified. Automated checks use mocked HTTP only. Earlier GPU/RunPod/phone/UID acceptance remains pending too; approving a phase does not establish those observations.
- The adapter covers the documented Docker-instance identity. VM/serverless environments without those markers are unsupported. It intentionally blocks unfamiliar/missing lifecycle states; API changes need review rather than permissive coercion. A successful read-only setup check cannot prove stop/delete permission.
- Stop retains storage charges; destroy deletes instance data. Capped accepted-request estimates are attributed to acceptance date and are not actual invoices or measured savings. A sender stopped before persisting acknowledgement may leave no accepted record. A desired state or missing target is insufficient proof of physical shutdown/deletion.
- Private repository, unpublished `0.1.1.dev8`, and existing TestPyPI 0.1.0 artifacts remain as approved. Production PyPI, new release tags, visibility changes and live cloud actions are outside this phase. The fresh-container check installs a local development wheel, not an index upload.
- Local Docker remains unavailable after the earlier disk problem; fresh GitHub runners supply actual rootless Linux/container evidence. No shared Docker restart, unrelated image cleanup, system service installation or credential change was performed.
- Existing memory/CPU policy, AWS/GCP transient helper disclosure, exporter API and database schema are unchanged. Vast has no new runtime dependency; the measured RSS result is a bounded smoke, not a worst-case resource guarantee.

Eight small phase commits (including the approval record and this report) follow the approved Phase 7 baseline. All Phase 8 product choices are resolved. **Work stops here with this Phase Report before Phase 9.**

## Approval record

Mithun approved Phase 8 and requested Phase 9 in chat on 2026-12-07, with small, frequent commits and a Phase Report before any Phase 10 work. The report commit's CI also passed all eight jobs: [run 47758833300](https://github.com/MrMithun101/idlestop/actions/runs/47758833300). Phase 9 scope needs a separate choice because the original specification ends at Phase 6.
