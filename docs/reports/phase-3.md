# Phase 3 report — enforcement and providers

Date: 2026-12-06. **Phase 3 implementation and automated verification are complete. Real RunPod/GPU/phone acceptance remains pending your manual checklist.** You chose mocked verification now and a user-run live stop test ([D-035](../../DECISIONS.md#d-035-verify-assigned-inventory-and-label-accepted-request-savings)). Phase 4 has not started; Vast remains the separately planned Phase 3b.

## What was built

- Explicit enforcement with WARNING, PRE_STOP_HOOK, STOPPING, STOPPED/request-accepted and STOP_FAILED states. Both instantaneous ACTIVE→IDLE→WARNING edges are audited. Dry run remains the default.
- Full warning window after the local warning is durable; activity/unknown/cancel/pause aborts pending work and resets qualification. Hook/preflight completion each requires a later fresh sample. Controls and sample freshness are rechecked around durable dispatch records.
- Responsive shell hooks with bounded output, known-secret redaction, process-group timeout/cancellation, default failure-abort and explicit continuation. A successful shell exit cannot certify a still-running checkpoint child. Driver-error backoff does not delay hook cleanup.
- Verified RunPod REST v2, EC2/boto3, Compute Engine REST/google-auth and Generic adapters. Targets come from local identity, never an arbitrary remote instance-ID option. Assigned count or an independently verified full-machine UUID declaration gates enforcement.
- Cloud retries bounded to three total attempts with 1/2-second backoff, state reconciliation first, and new idempotency intent per idle episode. Generic commands have separate stop/termination settings and no blind retries. Termination requires config plus the exact per-start acknowledgement; the flag alone does not enable enforcement.
- Transient AWS/GCP helper processes with nonmutating preflight followed by a separate action-release message. This preserves the resident memory budget while explicitly disclosing helper/combined memory costs.
- `cancel`, enforcement-aware start/status, full provider doctor, hook init setup and fast `test-stop`. NOOP displays/skips the countdown by default, optionally waits, runs the real configured hook, and calls only `provider.stop(dry=True)`; Generic action commands never run in NOOP.
- SQLite schema 3: per-kind notification attempts/cooldowns, pre-dispatch action intents, uncertain-delivery recovery and historical accepted-request savings snapshots. JSON report schema 2 attributes capped savings forecasts to acceptance date and preserves original quote provenance under what-if overrides.
- Warning/cancelled/stopping/accepted/error notification kinds, best-effort failures, and a bounded stopping-message opportunity while controls/sampling continue. No remote delivery requirement was added.
- Development version `0.1.0.dev3`, optional AWS/GCP extras compatible with Python 3.9, expanded scenario/contract/subprocess tests, rootless offline CI, provider RSS gates, setup/safety guides and the [manual RunPod checklist](../manual-runpod-check.md).

No diagnosis, exporter, real provider mutation, or package publication was performed. The implementation through `3b868c0` is split into 26 small commits; documentation/evidence/report commits follow.

## Files added or changed

| Files | Purpose |
| --- | --- |
| `src/idlestop/policy.py`, `enforcement.py` | Pure state machine and responsive effect orchestration |
| `src/idlestop/hooks.py`, `network.py` | Bounded subprocess capture/group cleanup and contextual secret-safe wire logging |
| `src/idlestop/providers/{__init__,base,select,metadata}.py` | Provider contracts, categorical results, opt-in identity discovery and inventory gate |
| `src/idlestop/providers/{runpod,aws,gcp,generic}.py` | Verified native adapter contracts and selected action semantics |
| `src/idlestop/providers/{process,aws_helper,gcp_helper}.py` | Bounded SDK/auth child protocol, fresh action release and cleanup |
| `src/idlestop/{daemon,cli,config,testflow}.py` | Main-loop effects, controls, config, doctor/init and provider NOOP flow |
| `src/idlestop/{storage,reporting}.py` | Transactional migration, action audit and capped historical savings forecasts |
| `src/idlestop/detector.py`, `gpu/mock.py` | Mode-neutral reason text and clearly synthetic, validator-compatible GPU UUIDs |
| `src/idlestop/notify/base.py`, `__init__.py`, `pyproject.toml` | Notification title, version, optional/development dependency constraints |
| `tests/unit/test_{policy,enforcement,enforcement_storage,start_safety,runpod,aws,gcp,provider_selection,testflow,phase3_cli}.py` | Transition, race, migration, API, permission and command safety checks |
| `tests/unit/test_{cli,daemon,detector,notify,reporting,storage}.py`, `tests/conftest.py` | Existing behavior regressions and explicit fake collaborators |
| `tests/scenarios/test_enforce_replays.py` | All ten scenarios through the real daemon with injected fake actions |
| `tests/integration/test_{hooks,aws_helper,generic,action_worker,enforce_notifications,phase2}.py` | Harmless real subprocess/IPC contracts, nonblocking effects and mocked notification flows |
| `.github/workflows/ci.yml`, `scripts/check_provider_memory.py` | Rootless provider-memory gate and native SDK/auth construction smoke |
| `docs/benchmarks/phase-3-*.json` | Final Mac/Linux and honestly labeled intermediate/before-isolation evidence |
| `README.md`, `DECISIONS.md`, existing config/cost/notification/manual guides | Current scope, approvals, contracts and historical phase pointers |
| `docs/providers.md`, `safety.md`, `manual-runpod-check.md`, this report | Provider semantics, safety boundaries, exact live test instructions and results |

`enforcement.py` keeps effects out of the detector/pure policy; `testflow.py` separates a real-hook/provider-NOOP setup check from actual eligibility. The shared helper protocol avoids retaining optional SDK/auth libraries in the monitor. Helpers, hooks and benchmark scripts are not future-phase placeholders.

## How to try it

Offline on this Mac or Linux checkout:

```sh
cd /Users/mithunselvananthan/Documents/ChatGPT/idlestop
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
idlestop --version
idlestop demo --price 2 --seconds 0
idlestop doctor --mock active_training
```

The explicit synthetic $2/hour demo reports **$15.00 estimated waste / $14.67 estimated would-have-saved**, makes no network calls and stops no machine. Without `--seconds 0`, it replays ten simulated hours in roughly thirty seconds. The accelerated demo ignores home notification/hook/provider settings.

An isolated ordinary background dry run (fresh home, no configured channels):

```sh
idlestop init --yes --price 2 --home /tmp/idlestop-phase3-trial
idlestop start --mock training_then_forgotten --home /tmp/idlestop-phase3-trial
idlestop status --json --home /tmp/idlestop-phase3-trial
idlestop report --all --json --home /tmp/idlestop-phase3-trial
idlestop pause 2h --home /tmp/idlestop-phase3-trial
idlestop resume --home /tmp/idlestop-phase3-trial
idlestop stop --home /tmp/idlestop-phase3-trial
```

Background mock uses real time, so a quick trial normally has zero qualified idle time. It honors any explicitly configured channels in its home; `start --mock --enforce` is refused.

For a real disposable RunPod pod, follow the full [Bash checklist](../manual-runpod-check.md). It installs on persistent storage, prompts for credentials without echo/history, verifies actual target/count/price and phone delivery, runs NOOP with a harmless real checkpoint marker, tests cancellation, then permits one real stop and verifies it independently in the console. It also restores dry-run/default timings. No agent-run live success is claimed.

After those prerequisites, the principal real-machine commands are:

```sh
idlestop doctor --check-provider --test-notification
idlestop test-stop
idlestop start --enforce
idlestop cancel
idlestop pause 2h
idlestop resume
idlestop stop
```

`test-stop` runs the real configured hook but no provider mutation/Generic action. Add `--wait-cancel-window` only to also exercise its test wait. Actual enforcement always waits its complete window. Optional adapters install with `python -m pip install -e '.[aws]'` or `'.[gcp]'`. Consult [providers](../providers.md) and [safety](../safety.md) before selecting real actions. No termination command is part of this manual acceptance trial.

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
python scripts/check_notification_memory.py
python scripts/check_provider_memory.py
docker build -f tests/integration/Dockerfile -t idlestop-test .
docker run --rm --network none --cap-drop ALL --security-opt no-new-privileges idlestop-test
docker run --rm --network none --cap-drop ALL --security-opt no-new-privileges idlestop-test python scripts/check_notification_memory.py
docker run --rm --network none --cap-drop ALL --security-opt no-new-privileges idlestop-test python scripts/check_provider_memory.py
```

## Test results

Actual final local Python 3.12.5 summary:

```text
Required test coverage of 75.0% reached. Total coverage: 89.96%
============================= 341 passed in 43.64s =============================
```

| Check | Result |
| --- | --- |
| Final Mac Python 3.12.5, coverage enabled | 341 passed; 89.96% overall |
| Final local Python 3.9 | 341 passed in 25.50s; strict typing also passed |
| Hosted Linux Python 3.9/3.10/3.11/3.12 | 341 tests passed on every version |
| Detector / policy / cost coverage | 100% / 100% / 99%, including branches; all ≥85% gates passed |
| Enforcement orchestration / reporting coverage | 93% / 100%, including branches |
| Ruff lint/format and strict mypy | Passed; 38 source files checked |
| Rootless Linux container, UID 10001, network disabled/capabilities dropped | All tests and both RSS checks passed |
| Wheel + source distribution | Built `0.1.0.dev3`; helpers, NOOP, catalog, ten scenarios, extras and typed marker verified |
| Fresh installed wheel | Normal entry point/version, offline exact-cost demo, mock doctor and new command help passed |
| Real RunPod stop / GPU / phone | **Pending user-run acceptance, not inferred from mocks** |

[CI run 47691415963](https://github.com/MrMithun101/idlestop/actions/runs/47691415963) passed all six jobs on final implementation/evidence commit `3b868c0`. Earlier run `47690506980` also passed before the last native-SDK factory regression. Documentation/report commits follow code verification.

The local suite used `PYTHONPATH=src .venv/bin/python -m pytest --cov=idlestop --cov-report=term-missing --cov-report=xml`. This desktop environment marks editable-install `.pth` files hidden between calls, so the explicit source path avoids that known environment quirk. A fresh ordinary wheel install worked independently; clean Linux CI uses ordinary editable installs.

Scenario coverage includes all ten required workloads through the real daemon/fake clock with injected fake providers. Training-then-forgotten stops within the required **30–45 simulated minutes from idle start**; forgotten Jupyter and pause-expiry also stop. The other seven never warn or stop. At the synthetic $2/hour, each stopped scenario asserts **$0.33 WARNING waste**, **$24.00 unknown-restart capped accepted-request forecast**, and **$0.00 dry-run potential**. That $24 is a forecast, not twelve observed powered-off hours. Dry-run exact totals from Phase 2 remain covered.

Additional tests verify every policy transition; activity/unknown/cancel at pending boundaries; controls arriving during audit; warning-write latency; preflight inventory changes; three-attempt exhaustion; delayed callbacks; hook failure/continuation, child cleanup and secret redaction; API identity/permission contracts; shared metadata budget and slow trickle; per-kind notification cooldowns; schema 1/2 migrations; ambiguous/restart recovery; termination gates/background flag forwarding; and real harmless NOOP hooks with forbidden Generic action markers remaining absent.

## Resource evidence

These are **RSS smoke measurements, not fresh thirty-minute Phase 3 CPU benchmarks**. The notification check runs the real dry-run daemon with three mocked channels. The provider check exercises the actual daemon/real action worker with a synthetic accepted action, full CLI/TLS construction, and separate native SDK/auth child checks. Network is blocked; SDK responses use Stubber and HTTP is synthetic.

All values below are bytes. Only resident rows are subject to the approved strict **<60,000,000-byte resident limit**; helper/combined costs are disclosed separately.

| Measurement | Mac Python 3.12.5 | Rootless Linux Python 3.12.16 |
| --- | ---: | ---: |
| Configured notification daemon peak | 52,707,328 | 51,916,800 |
| Mock enforce/CLI/TLS resident peak | 51,904,512 | 51,785,728 |
| AWS SDK helper peak | 76,693,504 | 64,327,680 |
| GCP auth/REST helper peak | 47,071,232 | 51,580,928 |
| AWS parent + helper upper bound | 128,598,016 | 116,113,408 |
| GCP parent + helper upper bound | 98,975,744 | 103,366,656 |

Combined figures sum separately measured high-water marks; they are **upper bounds, not sampled simultaneous peaks or PSS**. Helpers are transient, and only the selected provider is used in a monitor. Aggregate memory is not below 60 MB. Mithun explicitly chose SDK helper isolation over a larger resident AWS daemon; the same preference was applied when the inline GCP auth path also exceeded the resident limit (D-039).

Final raw evidence: [Mac notifications](../benchmarks/phase-3-notification-memory.json), [Mac enforce/provider helpers](../benchmarks/phase-3-provider-memory.json), [Linux CI with source/job provenance](../benchmarks/phase-3-linux-memory.json). [Before GCP isolation](../benchmarks/phase-3-before-gcp-isolation.json) and [intermediate isolation](../benchmarks/phase-3-provider-memory-intermediate.json) remain explicitly labeled historical evidence, not final-source measurements.

The [Phase 1 report](phase-1.md#resource-measurements) retains its historical thirty-minute CPU/RSS baselines. Neither those runs nor current smoke checks measure physical NVML/SMI overhead, every GPU count, slow endpoints, custom hooks or credential plugins. No new long-duration CPU claim is made for one-second pending-flow sampling.

## Decisions made

- [D-034](../../DECISIONS.md#d-034-phase-3-authorization-and-enforced-flow-boundaries): Phase 2 approval, Phase 3 authorization and stop-before-Phase-4 boundary.
- [D-035](../../DECISIONS.md#d-035-verify-assigned-inventory-and-label-accepted-request-savings): your count/UUID inventory choice, accepted-request cap model and mocked/live acceptance split.
- [D-036](../../DECISIONS.md#d-036-use-the-current-runpod-rest-v2-contract-and-pin-the-local-pod): verified RunPod v2, pinned pod, read-only NOOP limitation and storage semantics.
- [D-037](../../DECISIONS.md#d-037-ec2-uses-local-imdsv2-identity-and-an-actual-dryrun-permission-check): EC2 identity, real DryRun permission check, Spot/EBS constraints and no forced stop.
- [D-038](../../DECISIONS.md#d-038-compute-engine-rest-uses-adc-and-iam-checks-without-a-stop-mutation): GCP ADC/REST, IAM/Operation handling, Local SSD refusal and bounded metadata probing.
- [D-039](../../DECISIONS.md#d-039-isolate-the-optional-aws-sdk-from-the-resident-monitor): approved helper memory interpretation, GCP extension and separate combined-footprint disclosure.
- [D-040](../../DECISIONS.md#d-040-generic-actions-use-separate-stop-and-termination-commands): your separate Generic commands, no retries and verified Lambda limitation.
- [D-041](../../DECISIONS.md#d-041-give-each-notification-kind-its-own-cooldown): your per-kind cooldown choice, best-effort delivery and bounded stopping-message opportunity.
- [D-042](../../DECISIONS.md#d-042-attribute-capped-stop-estimates-to-the-acceptance-date): your acceptance-date forecast attribution and historical quote preservation.
- [D-043](../../DECISIONS.md#d-043-keep-enforcement-responsive-across-hook-preflight-and-audit-boundaries): fresh-sample/control boundaries, responsive cleanup and honest late acceptance.
- [D-044](../../DECISIONS.md#d-044-test-stop-is-a-fast-provider-noop-with-the-real-configured-hook): your fast NOOP choice, real hook, optional wait and no fabricated savings/action data.

## Known limitations / open questions

- **Live acceptance remains pending:** actual RunPod enforcement, physical GPU drivers/visibility, storage persistence and phone display require your checklist. Approval and mocks are not evidence of a real shutdown. No real stop or termination was attempted by the agent.
- RunPod NOOP validates read access/state/action availability, not mutation permission. AWS DryRun and GCP IAM checks cannot establish every operational condition. GCP pending Operations can fail later; API acceptance does not establish completed shutdown or ended billing.
- Stop/termination semantics differ: RunPod container disk clears on stop; retained storage/IPs can keep billing. GCP Local SSD stop is refused rather than silently discarded. Spot availability, restart behavior, external controllers and arbitrary Generic command semantics remain operational considerations.
- The monitor cannot recall an already-dispatched request, eliminate between-sample races, guarantee arbitrary hook correctness, or scrub secrets it cannot recognize. The approved process-group/output policy is documented; default hook failure aborts.
- Notifications are best-effort, with no blind retry after uncertain delivery. A final accepted alert/audit acknowledgement can be lost when the provider stops its sender immediately. Pending dispatches after a crash are unknown, not invented successes or blindly resumed actions.
- Savings are capped accepted-request forecasts, not actual billing reconciliation. The next monitor start on the same target provides a conservative running observation, not an exact boot timestamp. Unknown prices stay unknown; old unpriced data needs an explicit what-if rate.
- The <60 MB limit applies to resident monitor RSS under the approved interpretation. SDK helper/combined costs exceed it transiently as disclosed. Current smoke tests do not establish a new long-duration CPU budget or all hardware/custom-hook/auth configurations.
- Home locks prevent duplicate processes for one home, not multiple independently configured homes targeting the same pod/VM. Use one enforcing monitor per action target. SQLite needs reliable local locking/WAL semantics; JSONL still needs operational rotation.
- Vast is the separate planned Phase 3b; diagnosis, exporter/attribution and release/publishing remain later phases. No PyPI/TestPyPI publication occurred.

All Phase 3 product choices raised during implementation are resolved. The remaining user action is live RunPod acceptance and phase review. **Work stops here before Phase 4 until you approve the next phase.**

## Approval record

Mithun approved Phase 3 on 2026-12-06 and authorized Phase 4, with small, frequent commits and a Phase Report before Phase 5. The results above remain the historical Phase 3 record. This approval does not assert a completed real RunPod/GPU/phone acceptance test.
