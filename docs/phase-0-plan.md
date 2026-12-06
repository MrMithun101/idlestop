# Phase 0 — proposed implementation plan

Date: 2026-12-06. Status: **awaiting Mithun's approval; no implementation authorized yet.**

The [original specification](build-spec.md) is the source of truth. This document proposes resolutions where requirements need clarification. Proposed changes take effect only after approval. The [decision log](../DECISIONS.md) distinguishes confirmed requirements from proposals.

## Already confirmed

- Private GitHub repository: `MrMithun101/idlestop`.
- MIT license; copyright holder Mithun Selvananthan.
- Work one phase at a time, with small commits and a report before requesting approval for the next phase.
- Python 3.9+ and the specified stack, `src/` layout, Linux production support, rootless containers, and Mac mock development.
- No telemetry; dry run by default; unknown data blocks stopping; warn before every stop; stop rather than terminate by default.

## Layout and module boundaries

Keep the specified layout. Create modules when their phase begins, rather than adding empty implementations for future phases. Add `docs/reports/` for the required reports and retain this plan and the original specification as repository documentation.

| Boundary | Responsibility | Must not do |
| --- | --- | --- |
| `gpu/base.py`, `gpu/nvml.py`, `gpu/smi.py`, `gpu/mock.py` | Obtain GPU measurements and expose collection health | Decide policy or call providers |
| `host.py` | Network/CPU counters and best-effort process details | Interpret missing data as zero activity |
| `detector.py` | Pure classification, rolling window, keep-alives | Read files, send HTTP, stop anything |
| `policy.py` | State transitions and requested effects | Hide provider or subprocess calls inside classification |
| `daemon.py` | Sampling loop, effects, signals, locking, command handling | Override safety checks |
| `clock.py` | Wall time for records, monotonic elapsed time, deterministic fake time | Depend on real sleeps in scenario tests |
| `config.py`, `storage.py`, `cost.py` | Validated configuration, persistence, reproducible estimates | Fetch prices or credentials in the background |
| `notify/`, `providers/` | Explicitly configured external actions through narrow interfaces | Run real actions in CI or mock demos |
| `cli.py` | Parse commands, display results, send daemon control requests | Duplicate detector or policy logic |
| `diagnose.py`, `exporter.py` | Read-only findings and metrics in later phases | Trigger enforcement |

Alternative: combine the detector, policy, and daemon to reduce files. Trade-off: faster initial wiring, but harder to test safety independently. **Recommend keeping the specified separation** (D-003).

## Choices requiring approval

Each row gives alternatives and a recommendation. Approving the recommended package approves the **A** choices below; otherwise name the row and preferred option. None is silently accepted.

| ID | Question | A — recommended | B — alternative and trade-off |
| --- | --- | --- | --- |
| Q1 | Host sampling dependency | Read Linux `/proc` with the standard library; use synthetic host samples in Mac mock mode. Smaller dependency footprint. | Add `psutil` for simpler portable process sampling; more dependency and memory overhead to measure. |
| Q2 | Pause/resume/cancel transport | Durable requests in the existing SQLite database, transactional sequence numbers, acknowledgements, and a persistent pause deadline. Poll once per loop; no socket server. | Atomic control files under the home directory; easy to inspect, but needs extra locking and race handling. A Unix socket is a third option: faster acknowledgement, more lifecycle code. |
| Q3 | Sampling health and units | Keep the specified sample fields; wrap them in a batch carrying expected GPU identities, errors, and host/process visibility. Memory fields ending `_mb` mean MiB, documented explicitly; network MB/s means 1,000,000 bytes/s. | Make sample utilization and host fields nullable and rename memory fields `_mib`; clearer units but changes the supplied data model. |
| Q4 | Secret configuration | Replace webhook/topic values with `slack_webhook_env`, `discord_webhook_env`, `ntfy_topic_env`; optional non-secret `ntfy_base_url`. Read secret values only at runtime. | Keep the original key names, but define every value as an environment-variable name; less schema change, easier to misread. |
| Q5 | `provider: auto` and network permission | Make auto-detection local-only by default. Add `providers.allow_metadata_detection: false`; explicitly enabling it permits bounded AWS/GCP metadata probes. Explicit provider selection permits that provider's required metadata/auth/API traffic. | Treat selecting `auto` as consent to metadata probes; convenient, but broadens the default network behavior. |
| Q6 | Brief activity versus pending stop | Gap tolerance applies only while qualifying an idle window. Any current activity, keep-alive, or unknown cancels WARNING immediately. Re-sample after a hook and before every stop/retry; rebuild a full window after cancellation. | Reset the entire idle history on every active sample in all states; simpler, but removes the requested gap tolerance. |
| Q7 | Grace, pause, and elapsed windows | Grace and pause do not accumulate actionable idle history. A fresh full window starts when they end. Missing/late samples cannot fill the window. | Count idle samples during grace/pause and act immediately when suppression expires; faster, but less time for the user to react. |
| Q8 | Phase 1 scenarios requesting real stops/diagnosis | Test every scenario's classification and dry-run eligibility in Phase 1. Add enforce outcome assertions in Phase 3 and diagnostic assertions in Phase 4. | Move fake WARNING/stop orchestration into Phase 1; earlier full scenario assertions, but expands Phase 1 beyond dry-run paths. |
| Q9 | Cost and notification timing discrepancies | Preserve §9: waste accrues in IDLE/WARNING; hypothetical dry-run savings start after the cancel window. Describe a stop as occurring in 10 minutes, not "now". Label the pre-warning 30 minutes separately as observed idle time. | Count idle cost from the beginning of the qualifying window; more intuitive dollar examples, but changes §9's definition. |
| Q10 | Data for later per-GPU reports | Store bounded one-minute per-GPU summaries alongside the specified machine aggregates. Never persist full command lines by default; collect live details only for requested findings and keep stored findings redacted. | Keep only the original machine table; leaner storage, but historical per-GPU cost and user attribution cannot be reconstructed. |
| Q11 | GCP optional dependency | Use `httpx` REST plus optional `google-auth` for standard credentials, rather than the full Compute SDK. Verify token refresh and operation handling in Phase 3. | Use `google-cloud-compute`: simpler generated API objects, larger dependency tree and memory footprint. |
| Q12 | Hook execution and secret output | Preserve shell-string hooks via `/bin/sh -c`, timeout the process group, and redact known secret values before logging bounded stdout/stderr. Document that arbitrary command output cannot be guaranteed secret-free. | Require an argument list and log only exit status; avoids shell parsing and captured output secrets, but changes the requested hook interface and diagnostics. |
| Q13 | Notifications unavailable in enforce mode | Show the local warning and attempt configured notification channels; log failures and continue the countdown, as §13 suggests. No configured channel is required. | Require successful remote warning delivery before stopping; more protection against missed warnings, but notification outages prevent savings. |
| Q14 | Post-stop timing and partial visibility | Record a successful provider request as accepted, not proof the machine is off. Savings are estimates. If all machine GPUs cannot be observed, block enforcement and explain why; unsupported utilization is unknown. | Require a separate observer to verify shutdown/full inventory; stronger evidence but introduces infrastructure outside the specified local tool. |

Q6 is a safety clarification: retained idle history never authorizes stopping while a current GPU is active. Q5 requires explicit approval because the specification both requests automatic metadata probing and prohibits unconfigured network calls. Q12 requires acknowledging that arbitrary hook output can contain secrets that idlestop cannot recognize.

## Detector and policy details proposed for approval

- A GPU is idle at `util_gpu <= 5` **and** `util_mem <= 5`; use the configured thresholds. Missing/invalid metrics, zero discovered GPUs, incomplete inventory, or lost devices are unknown, never idle.
- All GPUs must be idle in the current complete sample. Memory allocation alone is not activity. Missing process names/users in containers remain `None`; if a configured keep-alive regex cannot be evaluated because process enumeration failed, treat that signal as unknown and block actions.
- Network keep-alive uses a 60-second time-weighted average of RX + TX. Warm-up, counter resets, or unreadable counters remain unknown until a valid averaging interval is available. Avoid counting the same interface traffic twice; document the Linux interface policy and test it.
- Evaluate the rolling interval `(now - idle_window, now]` only after a full window of observed history. At regular 10-second cadence a 30-minute window has 180 samples. Require at least 95% idle samples and no observed active stretch longer than 60 seconds. Test 60 seconds versus 61 seconds directly with fake time.
- The first active observation starts the observed burst. Detector samples cannot establish activity that happened between observations. A long scheduler gap invalidates continuity; never forward-fill missing data as idle.
- Qualifying history and permission to act are separate. Any currently active sample prevents entry to WARNING or STOPPING, even if the rolling idle fraction passes. In WARNING, any activity cancels, including a single active sample.
- A stop cancelled by activity, pause, explicit cancellation, a failed hook, or unknown data returns to ACTIVE and requires fresh qualification. This avoids immediate repeated warnings after `cancel`.
- Retry a failed stop at most three total attempts, with proposed delays of 1 and 2 seconds. Refresh telemetry/control requests before each attempt. Activity or unknown data aborts retries; retry exhaustion becomes STOP_FAILED and continues monitoring without an automatic retry loop for the same idle episode.
- Keep the main loop responsive while a hook runs: poll controls and telemetry; activity/cancel/pause aborts the stop flow. Terminate the hook process group on timeout. Generic stop commands are user code, not provider-safe primitives; the docs must make their behavior explicit.
- Use monotonic time for duration comparisons; use Unix timestamps for storage/pause deadlines. A restart reapplies startup grace and preserves an unexpired pause. A detected wall-clock jump makes the pause handling conservative and visible in logs.
- In Phase 1, reject enforce/terminate requests with an unimplemented-feature error. Demos never instantiate a real provider, including in later phases.

These details are the recommendation in D-004 through D-014, not an approved reinterpretation of the specification.

## Scenario format and sampling caveat

Keep the YAML segment format and add optional `seed`, `repeat`, per-GPU overrides, and timed control events. Validate scenario files with the same strictness as configuration. Seeded jitter is deterministic; the same clock and seed must reproduce the same transitions. Alternative: expand all repetition into explicit segments; simpler schema, much longer fixtures.

The spiky workload needs special attention: sampling a repeating few-second signal every ten seconds can repeatedly hit its idle portion. Test several phase offsets and use a one-second sampling variant of the same scenario to test the stated 25% average. **No claim that ten-second instantaneous samples catch every short burst.** If a representative offset incorrectly qualifies for stopping, report the failure and ask whether to change cadence or add an additional measured signal; do not weaken the expected scenario or invent synthetic GPU activity.

Phase 1 assertions cover all ten scenarios: steady training, epoch gaps, model download, boot grace, partial multi-GPU load, allowlisted process, and spiky work never become stop-eligible; forgotten training and notebook processes reach dry-run IDLE; pauses suppress actions and restart qualification when they expire. Enforced stop times and diagnoses belong to their approved phases (Q8).

## Config and persistence

Keep the original defaults and duration syntax. Reject unknown keys, invalid regexes, invalid ranges, zero/negative durations, non-finite prices, and invalid enum values, with the exact field in the error. Resolve home as `--home` > `IDLESTOP_HOME` > `~/.idlestop`; support the global option and command-level spelling promised by the spec.

Use the specified SQLite WAL schema and migration version table. Proposed extra tables are `control_requests`, `daemon_status`, and `gpu_sample_minutes`. Keep rolling ten-second detector history bounded in memory. Flush final partial aggregates on orderly shutdown. JSONL remains the human-readable transition log, with event IDs to identify duplicates if a crash interrupts mirroring. Crash consistency and disk-full errors must block unsafe actions rather than silently lose the audit trail.

Use a process-lifetime OS file lock plus pidfile, and check stale process identity before signalling from `stop`. Atomic file creation alone is insufficient to protect against PID reuse. These are ordinary background processes; no root or systemd dependency. Treat command-line text and logs as potentially sensitive; do not log environment dumps, authorization headers, webhook URLs, raw HTTP bodies, or full exception representations containing secrets.

## Phases and reviewable commit milestones

| Phase | Planned commit groups | Evidence before requesting the next approval |
| --- | --- | --- |
| 0 | Original specification; approved license; plan/decisions; phase report | Repository created, documents checked, choices presented; phase finishes only on approval |
| 1 | Packaging/config/clock; mock data; NVML/SMI/host; detector and scenario tests; dry-run policy/storage; daemon/control; CLI; CI and measurements | Editable install, sub-minute Mac demo, all applicable scenario and edge tests, coverage, lint/type checks, resource report, real-GPU checklist |
| 2 | Verified price data/cost math; report; notification adapters; wizard | Exact cost assertions and mocked notification tests; user-run real-GPU ntfy test with estimated dollars |
| 3 | RunPod adapter; warning/hooks/retries; AWS; GCP; generic; doctor/test-stop | Mocked provider tests, explicit terminate flag, safe RunPod checklist and user-confirmed real enforce stop |
| 3b | Vast adapter after documentation verification | Mocked contract tests and a separate manual provider checklist |
| 4 | Findings and scenario assertions | Forgotten notebook and spiky data-loading findings match expectations |
| 5 | Exporter; attribution; example scrape config | A real local scrape, stable metric contract, attribution tests |
| 6 | Stranger-facing docs/demo; release workflow; issue templates/tickets | Fresh-container TestPyPI install and verbatim quickstarts; external publishing actions only within that approved phase |

Every phase report lists built work, changed files, exact commands, the actual pytest summary, decision links, and limitations. Unit tests avoid real sleeps and network calls. CI runs Python 3.9–3.12, `ruff check`, `ruff format --check`, `mypy --strict src/`, and pytest coverage (85% on detector/policy/cost when present; 75% overall). Dependencies must resolve on 3.9; newer syntax and standard-library APIs need compatible alternatives.

For the Phase 1 budget, measure **30 real wall-clock minutes** of the actual daemon at normal cadence with mock telemetry, not only an accelerated FakeClock test. Report CPU time / elapsed time as a percentage of one core, peak and steady RSS, platform/Python/dependency versions, GPU count, sampling cadence, and startup versus steady-state values. Use the strict `<1%` and `<60 MB` budgets; do not call them passed based on a short run or estimated RSS. Alternative: a simulated 30-minute replay is faster but does not validate the runtime budget; recommend the real measurement. Run other checks concurrently without attributing their resource consumption to the daemon.

## Documentation research and remaining validation

Official sources checked for this proposal on 2026-12-06:

- [NVIDIA device queries](https://docs.nvidia.com/deploy/nvml-api/latest/api/group__nvmlDeviceQueries.html): device utilization is unavailable for MIG-enabled GPUs. Proposed handling is unknown/blocked enforcement, not zero utilization. This is a limitation for v1, not a promise of MIG support.
- [GCP REST instances.stop](https://docs.cloud.google.com/compute/docs/reference/rest/v1/instances/stop): returns an Operation. This supports the REST option; a successful submission is not completion.
- [GCP Application Default Credentials](https://docs.cloud.google.com/docs/authentication/application-default-credentials): describes environment, local credentials, and attached service-account lookup. This supports the optional auth-library proposal.

RunPod, AWS, Vast, Lambda, notification APIs, live GPU prices, stop/terminate storage semantics, and exact permission scopes will be verified from current official docs before their implementation phase. No endpoint, provider price, or unverified research anecdote from the original specification is being presented as independently established here. Provider code comments and decision entries will link exact sources when implemented. A failed documentation lookup is not verification.

## Approval needed

1. Approve the layout and boundaries above, the recommended **A** choices Q1–Q14, and the explicit detector/scenario/config/persistence/benchmark details; or identify exceptions to revise.
2. Confirm starting Phase 1 after that approval. No application source, packaging, tests, CI, provider calls, or install commands will be implemented before it.

License and GitHub visibility are already confirmed and do not need another decision. Real-GPU and provider access are not needed for this planning phase; later phase reports will clearly separate automated evidence from manual checks still awaiting your environment.
