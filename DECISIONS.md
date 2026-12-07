# Decisions

Dates use Mithun's America/Toronto calendar. **Confirmed** means explicitly chosen by Mithun. **Specified** means already required by the original build specification. **Proposed** means awaiting approval, not permission to implement. Mithun approved the recommended plan and authorized Phase 1 on 2026-12-06; proposed details below are now approved for their assigned phases. Approval does not authorize moving past Phase 1 without its report and a new confirmation.

## D-001: MIT license

**Date:** 2026-12-06  **Phase:** 0  **Status:** Confirmed
**Context:** The specification requests explicit license confirmation.
**Options:** (a) MIT (b) Apache-2.0 (c) defer.
**Decision:** (a), confirmed by Mithun in chat.
**Why:** Matches the license proposed in the specification.
**Trade-off:** The MIT terms provide broad reuse rights with limited conditions.
**Interview one-liner:** "I chose MIT so others can reuse and contribute to the tool under a short, familiar license."

## D-002: Private personal GitHub repository

**Date:** 2026-12-06  **Phase:** 0  **Status:** Confirmed
**Context:** Mithun requested a new repository and frequent commits; visibility was unspecified.
**Options:** (a) private personal repository (b) public personal repository.
**Decision:** (a), `MrMithun101/idlestop`, confirmed by Mithun in chat.
**Why:** Preserve control of visibility while the project is being built.
**Trade-off:** Outside contributors cannot view the repository without access.
**Interview one-liner:** "I kept development private while recording each reviewable milestone in Git."

## D-003: Keep separate sampling, detection, policy, and effects

**Date:** 2026-12-06  **Phase:** 0  **Status:** Approved on 2026-12-06
**Context:** Safety behavior should be testable without a GPU or provider account.
**Options:** (a) keep the specified modules (b) combine the detector, policy, and daemon.
**Decision:** Recommend (a); add planning/report documents and introduce code modules in their assigned phases.
**Why:** Pure detection and state transitions can be replayed deterministically; the daemon owns real effects.
**Trade-off:** More interfaces and files than a single loop. See [the boundaries and approval scope](docs/phase-0-plan.md#layout-and-module-boundaries).
**Interview one-liner:** "I separated deciding from acting so the safety rules can be tested without shutting down a machine."

## D-004: Preserve sample fields and make collection health explicit

**Date:** 2026-12-06  **Phase:** 0  **Status:** Approved on 2026-12-06
**Context:** The supplied sample objects cannot describe a missing GPU or unreadable host counters.
**Options:** (a) wrap samples with collection health and expected GPU identities (b) change individual fields to nullable values.
**Decision:** Recommend (a), Linux standard-library `/proc` sampling, MiB for existing memory fields, and decimal MB/s for network rates (Q1/Q3).
**Why:** Failed measurements must remain distinguishable from genuine zeros.
**Trade-off:** Linux-specific host code needs fixtures; Mac development uses synthetic host samples.
**Interview one-liner:** "A failed measurement is missing evidence, never proof that the GPU is idle."

## D-005: Idle means both utilization signals are low on every GPU

**Date:** 2026-12-06  **Phase:** 0  **Status:** Specified; inventory guard approved
**Context:** One busy GPU makes stopping the whole machine unsafe.
**Options:** (a) require all GPUs idle (b) stop if any GPU is idle (c) act per GPU.
**Decision:** The specification requires (a): GPU and memory-controller utilization both at or below their configurable thresholds, default 5%. Propose blocking enforcement if complete machine visibility cannot be established (Q14).
**Why:** Stopping the machine affects every GPU; allocated memory alone does not establish work.
**Trade-off:** Partly idle machines keep billing; report their waste rather than interrupt active work.
**Interview one-liner:** "We stop a whole machine, so every GPU must be idle before we act."

## D-006: Gap tolerance qualifies history but never overrides current activity

**Date:** 2026-12-06  **Phase:** 0  **Status:** Specified thresholds; boundary behavior approved
**Context:** Brief spikes should not reset detection forever, but stopping during any activity is forbidden.
**Options:** (a) tolerate brief activity only during qualification (b) reset history on every active sample.
**Decision:** Recommend (a): 30-minute window, at least 95% idle samples, no active stretch over 60 seconds, and a current inactive complete sample before action. Any activity in WARNING cancels immediately (Q6).
**Why:** Preserves both the requested tolerance and the stronger current-activity safety rule.
**Trade-off:** Conservative cancellation may postpone savings. Observations cannot prove what happened between samples.
**Interview one-liner:** "Brief spikes can fit the idle window, but any work during the warning cancels shutdown."

## D-007: Network traffic and configured processes keep a machine alive

**Date:** 2026-12-06  **Phase:** 0  **Status:** Specified thresholds; averaging details approved
**Context:** Downloads can leave GPU utilization at zero while useful work continues.
**Options:** (a) 60-second time-weighted RX+TX average (b) latest throughput observation only.
**Decision:** Recommend (a), using the specified 5 MB/s threshold and regex process keep-alives. Unknown required host/process information blocks actions.
**Why:** A stable window protects downloads without treating one brief packet burst as sustained work.
**Trade-off:** Recovery after unreadable counters requires valid history; interface accounting needs Linux-specific tests.
**Interview one-liner:** "Zero GPU utilization can mean a model is downloading, so we check network traffic too."

## D-008: Startup grace and pauses start a fresh qualification window

**Date:** 2026-12-06  **Phase:** 0  **Status:** Specified grace; reset behavior approved
**Context:** The specification does not say whether suppressed time counts toward an actionable idle window.
**Options:** (a) discard suppressed history (b) accumulate it and act when suppression ends.
**Decision:** Recommend (a); retain the specified 20-minute startup grace and reapply it after daemon restarts (Q7).
**Why:** Users get a full detection interval after boot or pause expiration.
**Trade-off:** An idle boot takes about 50 minutes to warn and 60 minutes to request stopping with default settings.
**Interview one-liner:** "Booting and pausing give the user breathing room before the idle countdown begins again."

## D-009: Dry run is the default and Phase 1 cannot enforce

**Date:** 2026-12-06  **Phase:** 0  **Status:** Specified; Phase 1 rejection behavior approved
**Context:** Users need to validate detection before trusting stop actions.
**Options:** (a) observe first (b) enforce immediately after installation.
**Decision:** The specification requires (a). Propose clear errors for enforce requests before Phase 3 and hard isolation between mock demos and real providers.
**Why:** Installing or trying the demo must never stop infrastructure.
**Trade-off:** Dry run reports potential savings but does not prevent charges.
**Interview one-liner:** "Installation only observes; stopping requires a deliberate opt-in."

## D-010: Stop rather than terminate

**Date:** 2026-12-06  **Phase:** 0  **Status:** Specified
**Context:** Destructive actions need a stronger signal of user intent.
**Options:** (a) stop by default (b) terminate by default.
**Decision:** (a); termination requires both configuration and the exact explicit CLI flag in the specification. Verify provider-specific semantics before implementing each adapter.
**Why:** Stopping is the default requested product behavior; provider storage implications must be documented rather than assumed.
**Trade-off:** Stopped machines may retain other billable resources; exact costs and data retention vary by provider and remain to be verified.
**Interview one-liner:** "The default action is stop; deleting resources takes an additional explicit choice."

## D-011: Warning and cancellation stay responsive throughout the stop flow

**Date:** 2026-12-06  **Phase:** 0  **Status:** Specified window; reset and retry details approved
**Context:** Activity or user commands may arrive during the cancel window, hook, or stop retries.
**Options:** (a) keep sampling and process controls throughout (b) block during hooks/retries.
**Decision:** Recommend (a), retain the ten-minute cancel window, rebuild qualification after cancellation, and re-check activity before every stop attempt. Three total attempts with proposed 1- and 2-second delays; no automatic retry loop after exhaustion.
**Why:** A previously idle machine may start work before a delayed action executes.
**Trade-off:** Requires explicit asynchronous subprocess/control orchestration.
**Interview one-liner:** "A stop decision expires as soon as work resumes, even while a safety hook is running."

## D-012: Failed hooks abort by default; hook output needs a policy

**Date:** 2026-12-06  **Phase:** 0  **Status:** Specified failure behavior; execution/logging approved
**Context:** Hooks can fail, hang, spawn children, or print secrets.
**Options:** (a) shell-string hook with bounded redacted output (b) argument-list hook with exit-status-only logging.
**Decision:** Recommend (a) to preserve the supplied interface, with process-group timeout/cancellation, known-secret redaction, and explicit documentation that arbitrary output cannot be perfectly scrubbed (Q12). Failure/timeout aborts unless the user explicitly configures otherwise.
**Why:** Preserve checkpoint workflows while preventing a failed hook from silently proceeding by default.
**Trade-off:** Mithun approved the bounded-output approach; arbitrary user code can still print unrecognized secrets. Revisit the exit-status-only alternative if stricter output isolation is needed.
**Interview one-liner:** "A failed checkpoint hook stops the shutdown, and the tool keeps monitoring."

## D-013: Reuse SQLite for daemon control

**Date:** 2026-12-06  **Phase:** 0  **Status:** Approved on 2026-12-06
**Context:** Pause/resume/cancel must work across shells without root or systemd.
**Options:** (a) transactional SQLite requests (b) atomic files with locks (c) Unix socket.
**Decision:** Recommend (a), sequence-numbered requests with acknowledgements and a persisted pause deadline (Q2).
**Why:** The project already depends on SQLite and needs durable control state.
**Trade-off:** Response latency is bounded by the polling loop rather than socket delivery; storage errors must be surfaced clearly.
**Interview one-liner:** "I reused the local database for reliable cross-shell controls without adding a background server."

## D-014: Store minute summaries and explicit schema versions

**Date:** 2026-12-06  **Phase:** 0  **Status:** Specified storage; extensions approved
**Context:** Long-running monitoring needs bounded disk use and later per-GPU reports.
**Options:** (a) machine plus per-GPU minute summaries (b) machine summaries only (c) every raw sample.
**Decision:** Recommend (a), retaining SQLite WAL, migrations, daily retention, and JSONL transition mirroring; add control/status tables and avoid persisted full command lines by default (Q10).
**Why:** Per-GPU waste cannot be reconstructed from a single machine average.
**Trade-off:** Extra schema and privacy choices; bounded aggregates lose short-lived detail needed for some retrospective diagnoses.
**Interview one-liner:** "We keep small summaries for useful reports rather than an endless stream of raw process data."

## D-015: Price and savings estimates follow explicit clocks and caps

**Date:** 2026-12-06  **Phase:** 0  **Status:** Specified math; message reconciliation approved
**Context:** The sample notification says "stop now", but enforcement has a ten-minute warning; the sample dollar amount also counts pre-IDLE time.
**Options:** (a) preserve §9 accounting and correct messages (b) count waste from the start of qualifying history.
**Decision:** Recommend (a): waste in IDLE/WARNING only, hypothetical savings after the cancel window, estimated stopped savings capped at 12 hours, CLI price > config > verified table > unknown. Whole-machine overrides are never multiplied by GPU count (Q9).
**Why:** Consistent arithmetic matters more than copying contradictory example wording.
**Trade-off:** Dollar totals differ from the illustrative messages; provider completion/restart may be unobservable, so savings remain estimates.
**Interview one-liner:** "Every dollar figure is an estimate with a stated price, time interval, and conservative cap."

## D-016: Missing container process details degrade safely

**Date:** 2026-12-06  **Phase:** 0  **Status:** Specified caveat; visibility handling approved
**Context:** A GPU PID may not exist in the container's process namespace.
**Options:** (a) preserve unknown name/user fields (b) treat an unresolved PID as no process.
**Decision:** (a), as specified; report visibility limits in doctor. Propose blocking actions when a configured process keep-alive cannot be checked, or full GPU coverage is unknown. Unsupported utilization is never zero.
**Why:** Lack of visibility is not evidence of inactivity.
**Trade-off:** Some containers and MIG setups cannot safely enforce. [NVIDIA's official device-query reference](https://docs.nvidia.com/deploy/nvml-api/latest/api/group__nvmlDeviceQueries.html) documents unavailable utilization queries on MIG-enabled GPUs; reviewed 2026-12-06.
**Interview one-liner:** "Containers can hide process identities; we show that limitation instead of guessing."

## D-017: Notification secrets belong in environment variables

**Date:** 2026-12-06  **Phase:** 0  **Status:** Approved on 2026-12-06
**Context:** The example YAML contains webhook-value keys, while the prose permits environment-variable names only.
**Options:** (a) explicit `_env` keys (b) original names containing environment-variable references.
**Decision:** Recommend (a) for Slack/Discord webhooks and the ntfy topic, with a non-secret optional ntfy base URL (Q4).
**Why:** The schema should make secret handling unambiguous.
**Trade-off:** Changes the example configuration before the first release; log redaction still needs defense against HTTP errors revealing URLs.
**Interview one-liner:** "Configuration names the secret; it never contains the secret itself."

## D-018: Provider detection must respect network consent

**Date:** 2026-12-06  **Phase:** 0  **Status:** Approved on 2026-12-06
**Context:** Automatic metadata probing conflicts with the prohibition on unconfigured network calls.
**Options:** (a) local auto-detection plus explicit metadata permission (b) treat auto mode as metadata consent.
**Decision:** Recommend (a), `providers.allow_metadata_detection: false` by default; explicit provider configuration permits that provider's required traffic (Q5).
**Why:** Local mock use and default observation should not contact cloud services unexpectedly.
**Trade-off:** AWS/GCP may need explicit configuration. Exact endpoints, credential scopes, and RunPod/AWS/GCP/Generic/Vast stop methods remain pending official verification in their implementation phases; no adapter choice is accepted by this entry.
**Phase 1 evidence:** `init` recognizes only the local `RUNPOD_POD_ID` variable, verified in the [official RunPod environment-variable reference](https://docs.runpod.io/pods/templates/environment-variables) on 2026-12-06. It recommends checking `/workspace` persistence before selecting that home directory; no RunPod API call or credential check is implemented.
**Interview one-liner:** "Automatic detection stays local until the user permits cloud metadata requests."

## D-019: Prefer a small GCP REST adapter with optional standard authentication

**Date:** 2026-12-06  **Phase:** 0  **Status:** Approved on 2026-12-06
**Context:** The specification asks whether REST is simpler than the Compute SDK.
**Options:** (a) `httpx` plus optional `google-auth` (b) `google-cloud-compute`.
**Decision:** Recommend (a), subject to Phase 3 verification (Q11).
**Why:** The required action has a documented REST interface; standard authentication avoids implementing credential refresh ourselves.
**Trade-off:** We must handle Operation results and errors explicitly. Official sources: [instances.stop](https://docs.cloud.google.com/compute/docs/reference/rest/v1/instances/stop) and [Application Default Credentials](https://docs.cloud.google.com/docs/authentication/application-default-credentials), reviewed 2026-12-06. A returned Operation does not establish that shutdown completed.
**Interview one-liner:** "I proposed a narrow REST adapter while keeping credential handling in Google's authentication library."

## D-020: Phase scenarios match the capabilities implemented so far

**Date:** 2026-12-06  **Phase:** 0  **Status:** Approved on 2026-12-06
**Context:** Phase 1 requires every scenario to pass, but some expected stops and findings are assigned to later phases.
**Options:** (a) assert dry-run eligibility first, then enforced stops and findings later (b) bring the fake enforcement flow into Phase 1.
**Decision:** Recommend (a) (Q8); deterministic seeded scenarios may add repeats, per-GPU overrides, and timed controls. Test spiky signals at multiple sample offsets and disclose sampling limitations.
**Why:** Phase 1 can validate detection without prematurely building enforcement or diagnosis.
**Trade-off:** Passing Phase 1 is not evidence of provider safety or diagnostic accuracy.
**Interview one-liner:** "Each phase proves the behavior it actually implements, with broader assertions added when the feature exists."

## D-021: Notification failure behavior remains explicit

**Date:** 2026-12-06  **Phase:** 0  **Status:** Approved on 2026-12-06
**Context:** Notifications must not crash the daemon; the specification does not explicitly require delivery before enforcing.
**Options:** (a) local warning plus best-effort remote delivery (b) require remote warning delivery to proceed.
**Decision:** Recommend (a), preserve the cancel window and log notification failures (Q13). A configured channel is optional.
**Why:** Follows the requested nonfatal notification behavior without adding a mandatory service dependency.
**Trade-off:** A user may miss a warning if delivery fails; Mithun approved this behavior in the plan; implementation still waits for Phase 3 authorization.
**Interview one-liner:** "Notification outages are logged and visible, and the warning countdown still exists locally."

## D-022: Measure resource use in real elapsed time

**Date:** 2026-12-06  **Phase:** 0  **Status:** Approved on 2026-12-06
**Context:** Accelerating six hours of samples does not prove steady daemon CPU or memory use.
**Options:** (a) measure a 30-minute normal-cadence mock daemon run (b) report only a fast simulated run.
**Decision:** Recommend (a), recording per-core CPU percentage, peak/steady RSS, environment, cadence, and GPU count against the strict specified budgets.
**Why:** The measurement must represent the process users will actually leave running.
**Trade-off:** At least thirty real minutes are needed in Phase 1; any Mac-only result must be labeled as such, with Linux/container confirmation separate.
**Interview one-liner:** "I measure the actual background process rather than treating a fast test as a performance benchmark."


## D-023: Keep Python 3.9 compatibility reproducible in CI

**Date:** 2026-12-06  **Phase:** 1  **Status:** Implemented within approved compatibility requirements
**Context:** Python 3.9 tests pass locally, but the first CI run could not install Python 3.9 on the new Ubuntu 26.04 `ubuntu-latest` runner. Newer Pydantic/Click source also uses syntax above the required baseline.
**Options:** (a) pin a compatible runner and dependency series (b) drop Python 3.9 support.
**Decision:** (a): Ubuntu 24.04, Pydantic >=2.9,<2.12, Click >=8.1,<8.2, and Python 3.9–3.12 test jobs. Pydantic model and Typer annotations use `Optional` where runtime evaluation needs it.
**Why:** Preserve the user-selected Python baseline instead of changing supported users to match a moving CI image.
**Trade-off:** Dependency caps need deliberate upgrades. The official [Python builds manifest](https://github.com/actions/python-versions/blob/main/versions-manifest.json), checked 2026-12-06, lists Python 3.9.25 builds for Ubuntu 22.04/24.04. Current action syntax is from [setup-python](https://github.com/actions/setup-python), [checkout](https://github.com/actions/checkout), and [upload-artifact](https://github.com/actions/upload-artifact).
**Interview one-liner:** "I caught a runner upgrade breaking our oldest supported Python and pinned the environment instead of silently dropping compatibility."

## D-024: NVML first; SMI only after initialization failure

**Date:** 2026-12-06  **Phase:** 1  **Status:** Implemented from specification
**Context:** A driver error during an otherwise working run must not turn missing metrics into idle samples.
**Options:** (a) retry NVML with unknown/active classification (b) switch collectors on any error.
**Decision:** (a), with bounded backoff and retained GPU identities. Only failed initialization selects SMI; `gpu/select.py` centralizes this boundary for the CLI and daemon. Both compute and graphics process queries are best-effort; unknown container identities stay absent.
**Why:** A monitoring failure cannot become evidence to stop a machine. Unsupported optional power readings remain unknown without discarding valid utilization.
**Trade-off:** A persistent NVML problem may need a restart or driver repair. SMI uses two bounded read-only queries per sample and depends on installed driver support for the selected fields; real-hardware verification remains in the manual checklist. Official sources checked 2026-12-06: [NVIDIA wrapper](https://pypi.org/project/nvidia-ml-py/), [device query APIs](https://docs.nvidia.com/deploy/nvml-api/latest/api/group__nvmlDeviceQueries.html), and [SMI selective queries/CSV flags](https://docs.nvidia.com/deploy/nvidia-smi/index.html#selective-query-options). Each adapter links these sources in its code.
**Interview one-liner:** "Driver errors make the tool more cautious, and they never become fake zero-utilization readings."

## D-025: Keep real-time runtime evidence separate from accelerated scenarios

**Date:** 2026-12-06  **Phase:** 1  **Status:** Implemented from approved plan
**Context:** Fast deterministic tests prove behavior, while ordinary background processes must satisfy a real resource budget.
**Options:** (a) run both forms of validation (b) infer resource use from fake time.
**Decision:** (a), using `scripts/benchmark.py` to launch the actual CLI daemon with RealClock, normal ten-second sampling, and one mock GPU for 30 real minutes. Record child CPU time and peak RSS, including CLI imports and startup; sample steady RSS separately.
**Why:** Low overhead must be measured in the process users actually run.
**Trade-off:** Mock measurements do not establish NVML/SMI overhead on a physical GPU or every host size. Linux container evidence is separate from Mac development evidence. The [Phase 1 report](docs/reports/phase-1.md) records exact environments, results, commands, and limitations.
**Interview one-liner:** "I test six-hour behavior in seconds, but measure CPU and memory against a real clock."


## D-026: Serialize first-time schema checks with migrations

**Date:** 2026-12-06  **Phase:** 1  **Status:** Implemented within approved SQLite architecture
**Context:** A later CI run exposed the background daemon and CLI readiness reader both observing a new database before its migration finished. A follow-up concurrency test also reproduced an immediate WAL initialization lock error.
**Options:** (a) serialize schema version checks inside SQLite and retry bounded WAL setup contention (b) add a separate schema-lock file.
**Decision:** (a): begin an immediate transaction before reading/creating the schema version, retain that transaction across individual migration statements, and bound initial WAL lock retries.
**Why:** Multiple local clients must see one completed schema, not attempt the same migration twice.
**Trade-off:** Initial connections may briefly wait for another initializer. A deterministic two-connection regression test preserves this property. Official contracts reviewed 2026-12-06: [Python executescript transaction behavior](https://docs.python.org/3/library/sqlite3.html#sqlite3.Connection.executescript) and [SQLite WAL contention](https://sqlite.org/wal.html#sometimes_queries_return_sqlite_busy_in_wal_mode); sources are also linked in code comments.
**Interview one-liner:** "CI caught a race between the daemon and its own readiness check, so I made schema inspection and migration one atomic operation."


## D-027: Phase 2 scope and live acceptance boundary

**Date:** 2026-12-06  **Phase:** 2  **Status:** Confirmed by Mithun
**Context:** Phase 1 is approved; Phase 2 adds costs, reports, and configured notifications. The specification also asks for a real-GPU ntfy acceptance test.
**Options:** (a) automated mock verification now plus a user-run real-GPU checklist (b) agent-run live acceptance with a supplied test machine.
**Decision:** Mithun selected (a). Build Phase 2, commit frequently, and stop with a Phase Report before Phase 3. No stop-capable provider or hook flow is authorized in this phase.
**Why:** Automated evidence can be completed without inventing real hardware or push-delivery success.
**Trade-off:** Live GPU/phone delivery remains explicitly pending the user's manual test.
**Interview one-liner:** "I separate what our mocks prove from what still needs a real GPU and phone."


## D-028: Preserve historical price snapshots and explicit report windows

**Date:** 2026-12-06  **Phase:** 2  **Status:** Confirmed by Mithun
**Context:** Repricing old idle time using today's config silently changes historical totals; “week” can mean a calendar week or a trailing interval.
**Options:** (a) snapshot prices per idle period, explicit what-if overrides, local-midnight today, trailing 168-hour week (b) reprice history with current settings and use Monday-start calendar weeks.
**Decision:** Mithun selected (a). Report `--price` is a labeled what-if estimate and never rewrites stored history.
**Why:** Old reports remain explainable when configuration or public prices change.
**Trade-off:** Legacy periods with no recorded rate remain unpriced unless the user explicitly supplies a report override; report date boundaries use the CLI host's local timezone.
**Interview one-liner:** "I preserve the price we actually used at the time and make retrospective repricing an explicit what-if."

## D-029: Bundle sourced RunPod estimates without guessing other providers

**Date:** 2026-12-06  **Phase:** 2  **Status:** Implemented under the specification's verified-price rule
**Context:** GPU names alone do not identify a universal cloud machine price, and the spec says to omit any price we cannot verify.
**Options:** (a) include specific, dated published estimates only (b) carry over illustrative prices or reuse one provider's rates for others.
**Decision:** (a). Bundle eight explicit GPU model/variant rates from the Pods hourly section of [RunPod pricing](https://www.runpod.io/pricing), checked 2026-12-06. Keep source, day, and scope notes on every row. No RunPod rate is a default AWS/GCP/unknown-provider rate. Whole-machine CLI/config overrides take precedence and are never multiplied by GPU count. Table estimates sum individual GPU matches, equivalent to multiplying for homogeneous machines.
**Why:** Unknown dollars are more honest than a precise-looking guess. The official [AWS pricing page](https://aws.amazon.com/ec2/pricing/on-demand/) and [GCP pricing page](https://cloud.google.com/products/compute/pricing) lookups did not establish an unambiguous whole-machine rate from GPU name alone; those table entries are omitted.
**Trade-off:** Unrecognized variants, conflicting matches, or unsupported providers show hours and a prompt to set a price. Published estimates can differ by availability, cloud, region, storage, and actual reservation. Monetary math uses Decimal; rounding to cents happens for display, not during interval accumulation.
**Interview one-liner:** "Every built-in price has a source and date, and unknown providers stay unknown instead of borrowing a misleading rate."


## D-030: Notifications use documented payloads and safe failure boundaries

**Date:** 2026-12-06  **Phase:** 2  **Status:** Implemented within approved notification scope
**Context:** A configured notification must not block GPU sampling, crash the daemon, leak endpoint secrets, or become a source of repeated messages.
**Options:** (a) a bounded background worker with persistent per-period attempts and cooldowns (b) synchronous delivery in the sampling loop with in-memory deduplication.
**Decision:** (a). A single worker has at most three queued messages; shutdown waits at most one second. SQLite records attempts before sending, applies per-channel cooldowns, and allows at most one dry-run attempt per channel per idle period. Failed/uncertain attempts are not retried automatically because a timeout may follow a successful post. Interrupted delivery is recorded as unknown.
**Why:** The detector must keep observing activity while a notification endpoint is slow or unavailable.
**Trade-off:** Delivery is best-effort: a failed or interrupted attempt can be lost rather than duplicated. Explicit notification tests can be repeated by the user. HTTP acceptance is not proof that a phone displayed a push.
**API contracts:** [Slack incoming webhooks](https://docs.slack.dev/messaging/sending-messages-using-incoming-webhooks/) use a JSON text body and plain `ok` acknowledgement. [Discord execute-webhook](https://docs.discord.com/developers/resources/webhook#execute-webhook) uses `content`, `wait=true` for confirmation, and disabled mentions. [ntfy publishing](https://docs.ntfy.sh/publish/) accepts a UTF-8 POST body; [topic rules](https://docs.ntfy.sh/publish/#picking-a-topic) permit up to 64 letters/numbers/dashes/underscores. All sources checked 2026-12-06 and linked in code.
**Secret handling:** Only environment-variable names are persisted. HTTPX/HTTPCore wire logs are suppressed within notification request contexts because [HTTPX logging](https://www.python-httpx.org/logging/) can reveal full URLs. Errors are categorical codes, never response bodies or exception strings. Redirects, ambient proxy discovery, and automatic retries are disabled. HTTPS is required except explicitly configured loopback HTTP for local testing. HTTPX uses per-operation inactivity [timeouts](https://www.python-httpx.org/advanced/timeouts/), not a claimed absolute request deadline.
**Compatibility:** HTTPX is constrained to >=0.27,<0.29 and AnyIO to >=4,<4.13, matching the Python 3.9-compatible installed series and keeping strict type-checking aligned across supported interpreters.
**Interview one-liner:** "A slow webhook never pauses monitoring, and an uncertain send is not blindly retried into duplicate alerts."


## D-031: Bill observed qualified intervals, not restart downtime

**Date:** 2026-12-06  **Phase:** 2  **Status:** Implemented from approved unknown-is-active and snapshot rules
**Context:** Closing an abandoned idle period at daemon restart time would mislabel downtime as observed waste. Version 1 also has no historical price snapshots.
**Options:** (a) checkpoint observed idle endpoints and migrate old prices as unknown (b) extend periods to restart and infer prices from today's config.
**Decision:** (a). Schema 2 records period prices, source/date, provider, cancel window, and last observed endpoint. Contiguous known samples advance the endpoint; gaps, clock jumps, and unknown telemetry do not. Restart/shutdown seals at that checkpoint. Legacy closed durations remain historical observations with unknown prices; an open legacy period is bounded by its last status heartbeat.
**Why:** Missing evidence must not become a precise dollar claim.
**Trade-off:** The final unobserved polling interval is conservatively excluded at shutdown. Reports are estimates at the sampling cadence, and old unpriced history needs an explicit report override to show dollars. `reporting.py` separates window selection and report formatting from the CLI and lets status reuse the same arithmetic.
**Interview one-liner:** "A crashed monitor cannot bill the hours it was not watching, so I checkpoint the last observation and preserve unknown legacy prices."

## D-032: Keep observed rental time distinct from qualified-idle waste

**Date:** 2026-12-06  **Phase:** 2  **Status:** Implemented from approved D-015/Q9
**Context:** The sample specification message counts the 30-minute qualifying window as waste, while the approved accounting starts waste when the state becomes IDLE.
**Options:** (a) label the two concepts separately (b) change the waste definition to match the illustrative message.
**Decision:** (a). Notifications lead with the estimated whole-machine hourly rate and separately label observed-window rental cost versus qualified-idle waste. They describe warning before stopping, never say enforce would stop immediately. Report potential savings begin after the period's recorded cancel window.
**Why:** The message and report must tell the same accounting story.
**Trade-off:** At the first idle notification, qualified-idle waste is zero even though rental time during qualification had a cost. Actual saved dollars remain zero in Phase 2 because no stop actions exist. Potential savings assume the future hook and provider stop succeed; they are not a guarantee. Decimal math multiplies duration by rate before dividing by 3600 so exact half-cent cases are not shifted by an intermediate repeating fraction.
**Interview one-liner:** "We show what the observation window cost without quietly counting it as shutdown-eligible waste."

## D-033: JSON reports preserve provenance and distinguish unknown from zero

**Date:** 2026-12-06  **Phase:** 2  **Status:** Implemented within approved reporting scope
**Context:** Mixed priced/unpriced periods must not produce a misleading zero or a subtotal presented as the total.
**Options:** (a) nullable totals plus explicit priced subtotal and unpriced seconds (b) silently treat unknown rates as zero.
**Decision:** (a). JSON schema version 1 uses USD strings rounded to cents for dollar amounts, numeric seconds/hours, and null for an unknown total. Biggest periods retain their historical quote, provider, source, and date even under a labeled what-if override. Totals round after accumulation; individual rounded rows may not add exactly to the rounded total.
**Why:** Human and machine readers can tell a genuine zero from absent pricing evidence.
**Trade-off:** Consumers must handle null and read the `estimated`/`is_what_if` flags. “All” is retained observed history, not data already removed by retention.
**Interview one-liner:** "Unknown dollars stay null, and a priced subtotal is explicitly a subtotal, never the total."

## D-034: Phase 3 authorization and enforced-flow boundaries

**Date:** 2026-12-06  **Phase:** 3  **Status:** Approved by Mithun in chat
**Context:** Mithun approved Phase 2 and authorized Phase 3 with small, frequent commits and a report before Phase 4.
**Options:** (a) implement the approved warning/hook/provider phase (b) continue into diagnosis without a phase review.
**Decision:** (a). Preserve the approved Phase 0 choices: dry run by default; any activity/unknown/control cancels pending enforcement; fresh sampling before every stop/retry; process-group hook cancellation; three stop attempts with 1/2-second backoff; terminate requires config plus the explicit flag. Implement RunPod first, then AWS/GCP/Generic. Vast is the separately scoped Phase 3b and must not be silently activated.
**Why:** Enabling stop capabilities requires preserving the user's safety rules at each boundary.
**Trade-off:** Real hardware/provider acceptance remains distinct from mocked verification; the Phase 3 report will state exactly what was exercised. Pending inventory/savings/live-test choices are being clarified separately before dependent work.
**Interview one-liner:** "I built the stop path only after phase approval and kept every safety boundary independently testable."

## D-035: Verify assigned inventory and label accepted-request savings

**Date:** 2026-12-06  **Phase:** 3  **Status:** Confirmed by Mithun
**Context:** A container can hide busy GPUs, and a machine cannot reliably observe its own completed shutdown.
**Options:** (a) provider assigned count or operator-declared full-machine UUID list, accepted-request capped estimates, mocked verification plus user-run live checklist (b) require external inventory and shutdown observation before any enforcement/savings claim.
**Decision:** Mithun selected (a) in chat. Block incomplete, conflicting or unknown assigned inventory; allow an explicitly configured full-machine UUID list when a provider cannot supply a count. Reconcile ambiguous provider results before retrying. Label accepted requests separately from shutdown confirmation. Estimate savings from acceptance to next observed restart, capped at the recorded 12-hour default; unknown restart uses that cap. Use mocked verification now; Mithun will run the real RunPod checklist.
**Why:** Protect unseen work while making local-only evidence and financial assumptions explicit.
**Trade-off:** Operator declarations must describe the entire assigned machine, never merely copy a container's restricted visible list. API acceptance cannot establish actual shutdown or billing. Live RunPod acceptance stays pending.
**Interview one-liner:** "We verify how many GPUs the action would affect, and never confuse an accepted stop request with observed power-off."

## D-036: Use the current RunPod REST v2 contract and pin the local pod

**Date:** 2026-12-06  **Phase:** 3  **Status:** Implemented from verified official documentation
**Context:** The current [API overview](https://docs.runpod.io/api-reference-v2/overview) marks REST v1 unavailable. Guessing the older stop endpoint would break enforcement.
**Options:** (a) verified REST v2 with bearer authentication (b) rely on an old REST endpoint or an installed CLI version.
**Decision:** (a). The public [v2 OpenAPI schema](https://api.runpod.io/v2/openapi.json), fetched 2026-12-06, specifies GET `/v2/pods/{id}`, POST `/v2/pods/{id}/action` with `action: stop`, and DELETE `/v2/pods/{id}` for termination. Only the local `RUNPOD_POD_ID` is targeted. GET validates matching ID, running status, unlocked state, allowed action, and `gpu.count`; responses containing user environment values are never logged. A fresh check is consumed by each real attempt; retries first recheck state. A previously attempted stop observed EXITED is reconciled without another POST.
**Why:** Stop exactly the locally assigned resource with a current documented contract.
**Trade-off:** RunPod has no documented stop dry-run/permission-test endpoint: `stop(dry=True)` does GET only and explicitly cannot prove mutation permission. The [environment-variable reference](https://docs.runpod.io/pods/templates/environment-variables) verifies the pod ID and pod-scoped API key. [Pod lifecycle documentation](https://docs.runpod.io/pods/manage-pods) and the schema distinguish preserved billable storage from irreversible pod termination. Live behavior remains a manual acceptance check.
**Interview one-liner:** "I verified the current API rather than copying an obsolete stop endpoint, and a noop check never sends a stop mutation."

**Storage clarification:** The [storage reference](https://docs.runpod.io/pods/storage/types), checked 2026-12-06, says container disk is cleared on stop, volume disk survives until pod deletion, and network volumes persist independently. The API schema's broad “keeping its disk” description must not be read as preserving the entire container filesystem. Keep checkpoints and monitor state on verified persistent storage and back up important data.

## D-037: EC2 uses local IMDSv2 identity and an actual DryRun permission check

**Date:** 2026-12-06  **Phase:** 3  **Status:** Implemented from verified official documentation
**Context:** Stop permission, resource identity, GPU assignment and storage semantics need separate checks.
**Options:** (a) EC2 API with the standard credential chain and local instance identity (b) an arbitrary configured instance ID or OS shutdown command.
**Decision:** (a). [IMDSv2](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/configuring-instance-metadata-service.html) supplies a token before the [identity document](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/instance-identity-documents.html). Pin instance ID, region and type; compare DescribeInstances and sum GPU counts from [DescribeInstanceTypes](https://docs.aws.amazon.com/boto3/latest/reference/services/ec2/client/describe_instance_types.html). [StopInstances](https://docs.aws.amazon.com/boto3/latest/reference/services/ec2/client/stop_instances.html) / [TerminateInstances](https://docs.aws.amazon.com/boto3/latest/reference/services/ec2/client/terminate_instances.html) use `DryRun=True` for permission checks; only `DryRunOperation` counts as success. Real stop is graceful (no force or skip-OS flags). SDK automatic retries are disabled in favor of policy retries and state reconciliation.
**Why:** A credential being present does not establish permission to act on the local machine.
**Trade-off:** Optional boto3 is pinned to a Python 3.9-compatible series. [IMDSv1 fallback is disabled](https://docs.aws.amazon.com/sdkref/latest/guide/feature-imds-credentials.html). Only EBS-backed stop is supported; [Spot restrictions](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/using-spot-instances-request.html) are checked and warned. Instance-store contents are lost, while EBS/IP costs can remain. The [OS shutdown alternative](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/Using_ChangingInstanceInitiatedShutdownBehavior.html) depends on shutdown behavior; it is documented, never silently substituted.
**Interview one-liner:** "I ask AWS to validate permissions without stopping anything and bind the eventual request to the instance the agent is actually running on."

## D-038: Compute Engine REST uses ADC and IAM checks without a stop mutation

**Date:** 2026-12-06  **Phase:** 3  **Status:** Implemented under approved Q11
**Context:** GCP returns asynchronous Operations and has no stop dry-run flag equivalent to AWS.
**Options:** (a) HTTPX REST plus optional google-auth (b) full Compute SDK.
**Decision:** (a), as approved. [Metadata](https://docs.cloud.google.com/compute/docs/metadata/querying-metadata) must return `Metadata-Flavor: Google`; pin project, zone, name and numeric VM ID. [Get](https://docs.cloud.google.com/compute/docs/reference/rest/v1/instances/get) validates identity/status and assigned accelerators; [testIamPermissions](https://docs.cloud.google.com/compute/docs/reference/rest/v1/instances/testIamPermissions) checks stop/delete permission. [Stop](https://docs.cloud.google.com/compute/docs/reference/rest/v1/instances/stop) and [delete](https://docs.cloud.google.com/compute/docs/reference/rest/v1/instances/delete) retain a nonzero UUID requestId across retries and validate the returned Operation target and errors. A pending Operation is accepted, never labeled completed shutdown.
**Why:** Keep the adapter small while delegating credential discovery/refresh to [google-auth ADC](https://google-auth.readthedocs.io/en/latest/reference/google.auth.html) and its documented [transport interface](https://google-auth.readthedocs.io/en/latest/reference/google.auth.transport.html). Auth traffic uses HTTPX with no ambient proxy/redirect handling.
**Trade-off:** The optional auth dependency is constrained for Python 3.9. Stop with Local SSD is blocked because [preservation/discard policy](https://docs.cloud.google.com/compute/docs/instances/stop-start-instance) needs an additional data decision; no silent `discardLocalSsd=true`. Spot/preemptible status is warned. Persistent resources can remain billable. All contracts were checked on 2026-12-06; CI uses mocked HTTP/auth only.
**Interview one-liner:** "A GCP noop checks identity and IAM, while a real stop records an Operation as accepted rather than pretending the VM is already off."

**Metadata timeout clarification:** Both permitted auto probes share a 0.8-second monotonic budget with bounded body reads and short per-operation timeouts. The documented [IPv4 metadata endpoint](https://docs.cloud.google.com/compute/docs/metadata/querying-metadata#metadata_server_endpoints) is equivalent to the hostname route and avoids off-cloud DNS stalls. A mock slow-trickle test verifies that expiry does not grant the next provider a new budget. OS scheduling can still delay a process; this is a bounded network-probe design, not a real-time scheduling guarantee.

## D-039: Isolate the optional AWS SDK from the resident monitor

**Date:** 2026-12-06  **Phase:** 3  **Status:** Confirmed by Mithun
**Context:** A measured full-CLI process peaked at 39,911,424 bytes; constructing the optional boto3 EC2 client raised it to 90,079,232 bytes on this Mac, above the 60 MB daemon RSS budget.
**Options:** (a) a transient SDK helper, with separate helper/combined-memory disclosure (b) allow a larger resident AWS daemon.
**Decision:** Mithun selected (a). Load boto3 only in a short-lived child. The helper first returns a read-only check, then waits for a second action message; the monitor refreshes telemetry/controls before releasing the action. EOF, timeout, or cleanup cannot authorize a request. Credentials are inherited, not placed in argv or protocol output. Native adapter tests use botocore Stubber.
**Why:** Preserve sampling responsiveness and the resident monitor's memory budget without replacing the required SDK.
**Trade-off:** Helper and combined peak memory can exceed 60 MB transiently and will be reported separately; isolating a process does not erase that memory cost. Helpers are bounded and cleaned up. Credential-chain plugins are user-configured code and may themselves consume resources/network.
**Interview one-liner:** "I measured the SDK's memory cost, got approval for the trade-off, and isolated it without hiding the combined footprint."

**Phase 3 verification update:** The fuller offline check also measured the inline GCP auth path at 63,291,392 bytes, above the resident limit. The same approved helper preference is therefore applied to GCP auth/REST. Both wrappers share the bounded two-message process protocol, with the GCP request UUID preserved across retries and replaced for a new idle episode. The report discloses parent, AWS helper, GCP helper, and combined upper bounds separately; helper isolation is not a claim that aggregate memory is below 60 MB.

## D-040: Generic actions use separate stop and termination commands

**Date:** 2026-12-06  **Phase:** 3  **Status:** Confirmed by Mithun
**Context:** A shell command's semantics cannot be inferred. The official [Lambda instance guide](https://docs.lambda.ai/public-cloud/on-demand/creating-managing-instances/), checked 2026-12-06, says instances cannot be suspended and OS shutdown leaves billing running.
**Options:** (a) separate `stop_command` and `terminate_command` (b) reuse one command for both modes.
**Decision:** Mithun selected (a). Only the command for the explicitly selected mode can run; terminate additionally requires the specified start acknowledgement. Noop checks configuration but never runs either command. Generic commands have bounded execution, cancellation and no automatic retries because arbitrary user code need not be idempotent. Default auto detection remains local-only, with Generic chosen only when its action command is explicitly configured.
**Why:** Never silently turn a stop configuration into deletion or claim guest shutdown ends provider billing.
**Trade-off:** The operator owns command correctness and permissions; a successful exit is not shutdown confirmation. Lambda requires a deliberately configured termination workflow and backups, not a fabricated stop API. Generic commands run as the current user, not via implicit sudo.
**Interview one-liner:** "A user script is an escape hatch, so stop and deletion have separate configurations and a noop never executes either."

## D-041: Give each notification kind its own cooldown

**Date:** 2026-12-06  **Phase:** 3  **Status:** Confirmed by Mithun
**Context:** Sharing one channel cooldown would suppress a cancellation or stopping message immediately after its warning.
**Options:** (a) per-channel, per-kind cooldown and one attempt per kind per idle period (b) one shared channel cooldown, allowing those later remote messages to be suppressed.
**Decision:** Mithun selected (a). Persist dry-run/warning/cancelled/stopping/accepted/error kinds separately; always log transitions locally. Keep attempts best-effort and do not blindly retry uncertain notification delivery.
**Why:** Distinct state changes must remain communicable without repeated idle spam.
**Trade-off:** A short flow can send several different messages on a channel. Repeated episodes still respect that kind's cooldown; local warning/countdown does not depend on successful remote delivery, as already approved in D-021.
**Interview one-liner:** "A warning must not silence the message telling you the stop was cancelled."

**Delivery opportunity:** Before dispatch, the monitor gives the stopping notification up to ten seconds to finish an attempt while continuing fresh samples and controls. Failures or timeout remain nonfatal under D-021. A final post-acceptance notification can still be lost if the provider shuts the process down immediately; no local tool can guarantee delivery after losing its own power.

## D-042: Attribute capped stop estimates to the acceptance date

**Date:** 2026-12-06  **Phase:** 3  **Status:** Confirmed by Mithun
**Context:** An unknown restart uses the full cap even immediately after acceptance; splitting that forecast at the current time would contradict the selected cap rule.
**Options:** (a) attribute each estimate to its accepted request's date (b) distribute an estimated stop interval across report windows.
**Decision:** Mithun selected (a). Idle waste still clips observed intervals to the selected window. Stop savings use historical action snapshots, are included when acceptance falls inside the report window, and use the recorded cap until a later observed restart supplies a shorter interval. Requests with failed/unknown delivery have no invented savings. JSON schema 2 exposes stop estimates and explicitly says shutdown is unconfirmed.
**Why:** Today's report can show the capped estimate associated with today's stop request without presenting future hours as observed idle history.
**Trade-off:** A later restart can revise that estimate, while historical prices stay fixed. These are accepted-request forecasts, not verified billing savings. Schema 3 also persists per-kind notification attempts/cooldowns and action audit records before dispatch.
**Interview one-liner:** "A stop's forecast belongs to the day it was accepted, and we revise duration when a restart is observed without rewriting its price."

## D-043: Keep enforcement responsive across hook, preflight and audit boundaries

**Date:** 2026-12-06  **Phase:** 3  **Status:** Implemented from approved Q6/Q7/Q12–Q14
**Context:** A hook, SDK request or disk flush can outlive the observation that originally qualified the stop.
**Options:** (a) separate effects from sampling and expire stale decisions (b) block the detector until each effect finishes.
**Decision:** (a). Sample at most one second apart during warning/hook/stop preparation (or the shorter configured cadence). A hook result and a provider preflight each require a later fresh sample before dispatch. Recheck controls before and after the durable action/audit writes; expire a sample older than 1.5 times that pending-flow cadence. Any activity/unknown/cancel/pause discards qualification and cancels pending work. Keep one provider operation in flight, reconcile before retries, and never automatically retry an arbitrary Generic command. Explicit `start --mock --enforce` is refused; replay enforcement tests inject fake providers and synthetic GPU UUIDs.
**Why:** Prior idleness cannot authorize a later action while work has resumed.
**Trade-off:** A cloud request already dispatched cannot be recalled. Late acceptance after cancellation is retained and clearly logged. Sampling cannot eliminate between-sample races; slow storage/telemetry instead blocks dispatch. Cleanup records uncertain delivery rather than inventing success. Physical-host coverage still depends on assigned count or the user's full-machine declaration.
**Interview one-liner:** "A stop decision has an expiry, and even the audit write cannot silently stretch that permission past a fresh observation."

## D-044: Test-stop is a fast provider NOOP with the real configured hook

**Date:** 2026-12-06  **Phase:** 3  **Status:** Confirmed by Mithun
**Context:** A setup check can verify the hook and provider without waiting through the real ten-minute cancel window.
**Options:** (a) clearly labeled fast NOOP that shows/skips the window but runs the real hook (b) wait the full configured window during NOOP too.
**Decision:** Mithun selected (a). `test-stop` checks local provider/permissions and assigned inventory, sends a labeled test warning, runs the real configured hook, rechecks prerequisites, and calls only `provider.stop(dry=True)`. Generic action commands never execute. The optional `--wait-cancel-window` can exercise the wait/cancel path, but real enforcement always waits its complete window independently. NOOP never fabricates idle periods, stop actions or savings.
**Why:** Give the user a practical setup check without changing actual enforcement safety.
**Trade-off:** NOOP is not side-effect-free: the user hook is real. It checks setup rather than proving idle eligibility, actual cloud mutation permission on RunPod, successful shutdown, or phone display. Failed notification/hook/check steps produce a failing result, even if explicit hook-failure continuation permits later dry checks. Test-stop refuses a home whose monitor is already running.
**Interview one-liner:** "The provider action is a noop, but I make the real hook and skipped test countdown impossible to confuse with a real enforce run."

## D-045: Phase 4 is read-only diagnosis, with a report before Phase 5

**Date:** 2026-12-06  **Phase:** 4  **Status:** Confirmed by Mithun
**Context:** Mithun approved Phase 3 and explicitly authorized Phase 4, with small, frequent commits and a Phase Report before Phase 5.
**Options:** (a) add the four specified explainable findings to reports (b) also start the exporter or Linux-user attribution.
**Decision:** (a). Implement memory-holding, CPU-correlated data-loading, repeated short-burst and partial multi-GPU findings. Diagnosis only observes and reports; it never supplies an enforcement signal or triggers a hook/provider action. Retain the Phase 3 manual RunPod acceptance as pending, rather than inferring a live pass from approval. Vast remains separate Phase 3b.
**Why:** Findings should explain observed inefficiency without changing the safety policy or starting another phase.
**Trade-off:** Heuristics suggest possible causes, not proven profiler results. Thresholds, historical process privacy and partial-GPU allocation require explicit product choices before implementation. Phase 5 exporter/attribution and release work remain out of scope.
**Interview one-liner:** "Diagnosis can suggest a better workload configuration, but it never gets a vote in the stop decision."

## D-046: Measure the GPU owner's CPU without guessing container PID mappings

**Date:** 2026-12-06  **Phase:** 4  **Status:** Implemented from approved Q1/Q10/Q14
**Context:** Host CPU load is not evidence that a particular GPU process is CPU-bound. A driver PID can also collide with an unrelated process inside a container.
**Options:** (a) use owner-only `/proc` deltas with positive host-PID-view evidence (b) substitute total CPU utilization (c) assume any matching visible PID is the owner.
**Decision:** (a). Read bounded `/proc/PID/stat` records only for GPU owners, subtract user+system ticks over monotonic elapsed time, and express CPU as percent of one core (which may exceed 100%). Track start-time ticks and discard reused/decreasing/unreadable counters. Confirm the same start time around the optional short-name read. Never use host CPU as an owner substitute. Limit collection to 128 distinct owners; exceeding that bound withholds CPU evidence.
**Why:** A diagnosis must show its evidence rather than confuse activity elsewhere with a data-loading problem.
**Trade-off:** The positive host-proc check conservatively requires the genuine `kthreadd` kernel thread at PID 2 (`Name`, `Pid`, `Kthread` fields). This is an implementation inference from the kernel boot sequence, not a general namespace-detection API. Missing/denied/older-kernel fields withhold CPU correlation, including ordinary isolated containers. No elevated privileges, mount changes or host PID sharing are requested. Only fixed program categories can leave the name parser; command arguments and usernames are not new diagnosis evidence. Persistence/privacy choice is recorded separately when confirmed.
**Sources checked 2026-12-06:** [kernel `/proc` fields](https://docs.kernel.org/filesystems/proc.html), [kernel init/kthreadd creation in `init_pid_ns`](https://raw.githubusercontent.com/torvalds/linux/v6.17/init/main.c), [NVIDIA maintainer explanation of host PIDs](https://github.com/NVIDIA/nvidia-docker/issues/1483), [NVIDIA process-ID/memory struct](https://docs.nvidia.com/deploy/nvml-api/latest/api/structnvmlProcessInfo__t.html), [NVIDIA process/namespace privacy guidance](https://docs.nvidia.com/health-validation/operating/integration).
**Interview one-liner:** "I measure the GPU owner's CPU, and if I cannot align its PID safely, I report less rather than diagnose the wrong process."

## D-047: Five-minute explainable diagnosis with conservative evidence gates

**Date:** 2026-12-06  **Phase:** 4  **Status:** Confirmed by Mithun
**Context:** The specification names four heuristics without defining observation windows or confidence thresholds.
**Options:** (a) configurable five-minute windows with explicit coverage/thresholds (b) fifteen-minute windows (c) user-selected thresholds.
**Decision:** Mithun selected (a): ≥80% valid coverage; memory holding requires ≥90% GPU-idle time and sustained ≥256 MiB attributed to a process; data loading requires mean GPU utilization ≤40%, at least three repeated short idle/busy cycles and owner CPU ≥80% of one core for at least half the window. Short-burst advice requires three completed idle-bracketed busy bursts ≤60 seconds. Partial-GPU advice requires ≥80% idle time and ≥20% observed time idle alongside a busy peer. CPU-correlated data loading takes precedence over generic short-burst advice. All rule thresholds are configurable under `diagnosis`.
**Why:** Suggestions should require sustained, inspectable evidence instead of one low-utilization sample.
**Trade-off:** Nonoverlapping windows use time-weighted observations from consecutive complete GPU readings, not every raw sample. A gap over 1.5×cadence is unobserved and breaks cycles; clock, inventory/index or price changes reset pending evidence. Window boundaries also break cycles. No incomplete shutdown window is promoted to a full finding. Sampling can alias sub-cadence bursts. Grace/pause/keep-alives suppress enforcement, not observation-only diagnosis. CPU worker children are not summed into their parent. Suggestions remain hypotheses, never stop eligibility.
**Sources checked 2026-12-06:** [PyTorch tuning guidance](https://docs.pytorch.org/tutorials/recipes/recipes/tuning_guide.html), [DataLoader worker/pinned-memory/prefetch contract](https://docs.pytorch.org/docs/2.15/data.html#torch.utils.data.DataLoader). These support possible tuning options, not a claim that utilization alone proves the cause. No PyTorch dependency or automatic workload edits are added.
**Interview one-liner:** "Each suggestion has a small explainable rule and enough observed time behind it, with a clear distinction between evidence and a possible cause."

Implementation note: the window/cadence cross-field constraint retains the exact `diagnosis.window` error path through [Pydantic structured validation errors](https://docs.pydantic.dev/latest/api/pydantic_core/#pydantic_core.ValidationError.from_exception_data), checked 2026-12-06. The CLI continues to omit input values and exception contexts.

## D-048: Partial-GPU dollars are a separate equal-share allocation

**Date:** 2026-12-06  **Phase:** 4  **Status:** Confirmed by Mithun
**Context:** A whole-machine price does not reveal the actual marginal price of an unused GPU, especially on heterogeneous machines.
**Options:** (a) divide the recorded machine rate equally among GPUs and label it separately (b) report partial-idle time without dollars.
**Decision:** Mithun selected (a). Price the observed idle time alongside a busy peer using recorded whole-machine rate / recorded GPU count. Keep this allocation separate from qualified machine waste, dry-run potential and accepted-stop forecasts. Preserve quote provenance; an explicit report `--price` is a labeled what-if. Unknown prices remain unknown, including a separate priced subtotal when only part of a finding is priced.
**Why:** Show the cost exposure of a larger-than-needed instance without inventing per-GPU billing or double-counting the machine totals.
**Trade-off:** Equal allocation is a comparison aid, not a provider bill, guaranteed savings, or evidence that the workload fits a smaller instance. It deliberately does not weight heterogeneous GPU models. Report-window clipping of a completed diagnosis window prorates its aggregate statistics, clearly labeled approximate.
**Interview one-liner:** "I can show what share of the rental an idle GPU represents without pretending that removing it guarantees that saving."

## D-049: Historical diagnosis stores minimal redacted evidence

**Date:** 2026-12-06  **Phase:** 4  **Status:** Confirmed by Mithun
**Context:** Historical findings need process evidence, but full command arguments can contain credentials and user attribution belongs to Phase 5.
**Options:** (a) PID, a fixed program category and numeric evidence (b) numeric evidence and PID only.
**Decision:** Mithun selected (a). Persist only fixed rule kinds/categories, GPU identity, PID/start-time ticks, observed/idle/CPU/memory/cycle statistics, rule snapshots and price provenance. Never persist argv, arbitrary executable names or usernames for diagnosis. CPU correlation requires verified host PID view and stable process start time. Missing mappings remain unknown. Process-memory findings can still name the driver-reported PID with an unknown program category.
**Why:** Retain useful explanations without storing secrets in command arguments or adding Linux-user attribution early.
**Trade-off:** Historical reports cannot show the full command. Process identity is scoped to one monitor session to avoid merging reused PIDs across restarts. Accumulation is bounded to 64 GPUs and 128 process identities per GPU/window; truncated owner evidence suppresses process-specific diagnoses. Retention follows the existing daily SQLite cleanup. Legacy databases have no invented historical CPU/burst findings.
**Interview one-liner:** "I save the evidence needed to explain a finding, not the command line that might contain somebody's token."

## D-050: Report overlapping diagnosis windows with labeled approximation

**Date:** 2026-12-06  **Phase:** 4  **Status:** Confirmed by Mithun
**Context:** Local midnight or the trailing-week boundary can cut through a completed five-minute evidence window; its exact subwindow burst/idle timing is not stored.
**Options:** (a) include overlap and prorate aggregate time/dollars, labeling the approximation (b) include fully contained windows only.
**Decision:** Mithun selected (a). Findings still cite their full original window and recorded rules, while in-range statistics and equal-share allocations are proportional estimates. Clipped cycle counts are labeled estimates; observed maximum memory stays the original window maximum, not an invented subwindow measurement. Repeated findings group by kind/GPU and, for process findings, monitor session/PID/start-time identity.
**Why:** Preserve useful boundary evidence while admitting the resolution of the stored data.
**Trade-off:** A finding can rely on evidence just outside the selected report range. JSON exposes original boundaries and `range_clipping_approximate`; text explains this. Additive findings fields extend report JSON schema 2 with diagnosis schema 1. Separate `diagnosis_reporting.py` keeps range/allocation aggregation apart from pure heuristics and avoids a storage import cycle. The daemon's per-sample cost query explicitly skips historical diagnosis aggregation, so report history does not slow its enforcement loop.
**Interview one-liner:** "A five-minute summary cannot tell me the exact second an event happened, so boundary reports show the approximation rather than fake precision."

## D-051: Verify the assigned inventory before allocating whole-machine dollars

**Date:** 2026-12-06  **Phase:** 4  **Status:** Confirmed by Mithun
**Context:** A container may expose fewer GPUs than the machine covered by a whole-machine price. Dividing that price by the visible count could overstate each idle GPU's share.
**Options:** (a) show partial-idle time but withhold dollars until assigned inventory is verified (b) allocate across visible GPUs with an assumption label.
**Decision:** Mithun selected (a). A current successful enforcement provider check with matching count, or an independently configured full-machine UUID declaration, can verify the divisor. A known count conflict still blocks allocation. Mock/demo scenarios explicitly declare their complete synthetic inventory. Diagnosis makes no additional cloud calls for this purpose. An inventory-verification change restarts its pending evidence window. Price overrides cannot bypass this gate, even at an explicit zero rate.
**Why:** A known hourly price does not make an unknown GPU divisor trustworthy.
**Trade-off:** Ordinary dry-run containers can get useful time findings without a dollar allocation. JSON distinguishes unverified-inventory time from verified-but-unpriced time, retains allocation/count/verification snapshots, and exposes only the verified priced subtotal when evidence is mixed.
**Interview one-liner:** "Before dividing a whole-machine bill among GPUs, I need to know that I can actually see the whole assignment."

## D-052: Phase 5 adds metrics and report-only attribution, then stops

**Date:** 2026-12-06  **Phase:** 5  **Status:** Confirmed by Mithun
**Context:** Mithun approved Phase 4 and authorized Phase 5 with small, frequent commits and a Phase Report before Phase 6.
**Options:** (a) build the specified Prometheus endpoint and Linux-user idle-holder reports (b) also start release/publishing work.
**Decision:** (a). Implement an explicitly invoked exporter and report-only attribution, verify a real local Prometheus scrape, document the metric names as a stable API, and provide a sample scrape config. Neither feature participates in enforcement. Stop with a Phase 5 report before Phase 6. Real GPU/RunPod/phone acceptance from earlier phases remains pending; Vast stays separate Phase 3b.
**Why:** Make the existing monitor observable without changing the action policy or treating a phase approval as live-provider evidence.
**Trade-off:** Exporter access, durable counter scope and attribution identity/privacy require explicit product choices before implementation. No release workflow, PyPI/TestPyPI publication or issue creation is authorized in this phase.
**Interview one-liner:** "Metrics and attribution explain the monitor's work; they cannot initiate a stop or silently publish a release."

## D-053: Explicit foreground exporter with a loopback default

**Date:** 2026-12-06  **Phase:** 5  **Status:** Confirmed by Mithun
**Context:** The specification names an endpoint/port without defining access or an additional client dependency.
**Options:** (a) standard-library foreground server, read-only SQLite snapshots, loopback by default (b) official Prometheus client as an extra dependency.
**Decision:** Mithun selected (a). `idlestop exporter` serves `/metrics` at `127.0.0.1:9877` by default. An explicit `--host` can expose the unauthenticated endpoint to a trusted scraper. It does not start the monitor, collect live GPU/process data, migrate a database, send outbound telemetry or call providers. Keep UID/process/provider-secret data out of metric labels. Document the Prometheus text contract and a sample scrape config.
**Why:** Export the monitor's observations without duplicating its sampling work or adding a runtime dependency.
**Trade-off:** Remote binding exposes metrics without built-in authentication/TLS and must be restricted by the operator. Missing/old databases cannot be silently upgraded by a scrape. Standard SQLite WAL coordination files may still be involved in read-only access; do not use immutable mode against a live database.
**Sources checked 2026-12-06:** [Prometheus text exposition](https://prometheus.io/docs/instrumenting/exposition_formats/), [naming](https://prometheus.io/docs/practices/naming/), [scrape configuration](https://prometheus.io/docs/prometheus/latest/configuration/configuration/#scrape_config), [SQLite read-only WAL](https://sqlite.org/wal.html#read_only_databases).
**Interview one-liner:** "The exporter is an explicitly started reader with a loopback default, not another monitor or a hidden network sender."

## D-054: Counters persist from the upgrade's first observation

**Date:** 2026-12-06  **Phase:** 5  **Status:** Confirmed by Mithun
**Context:** Prometheus `_total` series need monotonic semantics even when reports retain only a bounded history.
**Options:** (a) durable counters beginning at the Phase 5 upgrade (b) reset counters on every monitor start.
**Decision:** Mithun selected (a). Start an explicitly exposed counter epoch at the first Phase 5 observation, with no fabricated earlier/deleted history. Accumulate qualified observed IDLE/WARNING seconds using historical rates; preserve totals through retention and restarts. Count accepted stop requests once, not confirmed power-offs. GPU labels use UUIDs. If any counted idle time is unpriced, omit the full waste-dollar sample and expose a separately named priced subtotal and unpriced seconds. Missing/stale telemetry gets health/UNKNOWN indicators, never invented zero GPU load.
**Why:** Scrapes and retention must not rewrite already observed totals or disguise unknown cost as zero.
**Trade-off:** These counters differ from date-filtered retained reports and reset only with a new/replaced database. An upgrade cannot reconstruct deleted history. Future price changes cannot price earlier unknown time. Accepted requests remain estimates of action delivery, not proof of billing savings. Stale status is determined from persisted heartbeat age rather than probing providers.
**Sources:** [Prometheus metric types](https://prometheus.io/docs/concepts/metric_types/), [naming conventions](https://prometheus.io/docs/practices/naming/).
**Interview one-liner:** "A counter remembers observed work after retention removes the detail, while unknown costs and accepted stops keep their honest meanings."

## D-055: User attribution is opt-in, numeric, and report-only

**Date:** 2026-12-06  **Phase:** 5  **Status:** Confirmed by Mithun
**Context:** Shared-server reports need ownership, but earlier diagnosis deliberately stores no usernames and process visibility can be incomplete.
**Options:** (a) opt-in numeric UIDs only (b) opt-in UIDs plus current username resolution in reports.
**Decision:** Mithun selected (a), with `attribution.enabled: false` by default. Split observed idle-holder GPU-seconds equally among holding processes and group shares by UID. Keep unknown identity in an explicit bucket. Show time/memory evidence, not invented per-user dollar charges. Do not add UID/process labels to Prometheus or change enforcement. No argv, arbitrary program names or usernames are added to attribution history.
**Why:** A shared-server user can opt into useful ownership evidence without quietly broadening the default privacy footprint.
**Trade-off:** A UID is scoped to the observed machine/namespace and time, not a permanent person identity. Missing or unverified mappings stay unknown. The real/effective UID convention and observation-window details are confirmed separately before implementation.
**Interview one-liner:** "Attribution shares observed idle GPU time without turning a guessed username into a bill or a stop signal."

## D-056: Attribute observed minutes to verified effective UIDs

**Date:** 2026-12-06  **Phase:** 5  **Status:** Confirmed by Mithun
**Context:** Linux exposes several UIDs, and waiting for a five-minute diagnosis would omit shorter idle-holder episodes.
**Options:** UID: (a) effective UID at observation (b) real UID; evidence: (a) independent observed-minute aggregates (b) only complete five-minute findings.
**Decision:** Mithun selected (a) for both. Verify effective UID around a stable process start time and conservatively require aligned host PID/UID views. Attribute independently of diagnosis and the thirty-minute enforcement window, including grace/pause time. Flush observed partial minutes on orderly shutdown. Date-boundary proration is explicitly approximate. Split GPU-seconds equally among qualifying memory-holding processes, then group by numeric UID. Incomplete owner enumeration or memory accounting makes the GPU interval unknown rather than guessing a denominator.
**Why:** Useful ownership reporting should not require enforcement eligibility or silently assign another process's activity.
**Trade-off:** Effective UID can change; it identifies observed credentials, not a permanent person or launching account. Read `Uid` from process status rather than proc-directory ownership; the latter can change with dumpability and namespace mappings. Require the full identity UID map as a conservative positive check. Missing/denied/remapped identities remain unknown; no new privileges or namespace changes. GPU-seconds can exceed wall time on multi-GPU machines, and this is not a user invoice.
**Sources checked 2026-12-06:** [Linux `/proc` status UIDs](https://docs.kernel.org/filesystems/proc.html), [Linux user namespaces and UID maps](https://man7.org/linux/man-pages/man7/user_namespaces.7.html), [NVIDIA host PID limitation](https://github.com/NVIDIA/nvidia-docker/issues/1483).
**Interview one-liner:** "I share only observed idle-holder time, using verified credentials and an unknown bucket whenever the evidence cannot support a user assignment."

## D-057: Validate the stable text endpoint with an actual isolated Prometheus

**Date:** 2026-12-06  **Phase:** 5  **Status:** Implemented from the approved exporter/counter choices
**Context:** A handcrafted text endpoint needs protocol acceptance beyond string assertions, and cannot make sampling wait for a scraper.
**Options:** (a) actual local Prometheus plus promtool against synthetic persisted data (b) HTTP/string tests alone.
**Decision:** (a), alongside unit/real-HTTP tests. Use the official Prometheus 3.16.0 image and run the exporter and real scraper as UID 10001 with external container networking/capabilities disabled. Validate the example config and metrics using promtool, then query `up` and the actual metrics through Prometheus's HTTP API. This is real scrape acceptance, not a claim of real GPU/provider data. The runtime exporter remains standard-library only.
**Why:** A real parser, scrape and PromQL result catch wire-format mistakes that a mirrored formatter test can miss.
**Trade-off:** The explicit foreground exporter is an additional long-lived process; its RSS and the combined footprint are disclosed separately from the monitor's budget. The server bounds requests to four concurrent connections, two-second socket timeouts, short SQLite reads and no reverse DNS. Stopped/stale/unknown status emits UNKNOWN and omits GPU load; cumulative counters remain available. Default freshness is max(60 seconds, three recorded sample intervals), overrideable by positive `--stale-after`. Missing/corrupt/unsupported data returns categorical 503, never a scrape-triggered migration or fake zero. This basic server belongs on loopback or a trusted restricted network, not the public internet.
**Sources checked 2026-12-06:** [official release](https://github.com/prometheus/prometheus/releases/tag/v3.16.0), [official Docker installation](https://prometheus.io/docs/prometheus/latest/installation/), [text exposition](https://prometheus.io/docs/instrumenting/exposition_formats/), [promtool](https://prometheus.io/docs/prometheus/latest/command-line/promtool/), [instant-query API](https://prometheus.io/docs/prometheus/latest/querying/api/#instant-queries), [Python HTTP server](https://docs.python.org/3/library/http.server.html).
**Interview one-liner:** "I proved an actual Prometheus can scrape and query it, while keeping the endpoint a bounded reader rather than another actor in the monitor."

## D-058: Prepare 0.1.0 with TestPyPI acceptance before stopping
**Date:** 2026-12-06  **Phase:** 6
**Context:** Mithun approved Phase 5 and authorized the release phase. The GitHub repository remains private, while an uploaded TestPyPI package is publicly downloadable.
**Options:** (a) prepare the release and configure a TestPyPI trusted publisher with the owner's help (b) prepare files but leave upload acceptance pending.
**Decision:** Mithun chose (a). Build version 0.1.0, stranger-facing documentation, a reproducible GIF, trusted publishing and four bounded starter tickets. Provide exact publisher settings; the owner configures the TestPyPI account. Stop with a Phase Report before Phase 7.
**Why:** TestPyPI proves the public package installation path without silently making a production PyPI release or changing repository visibility.
**Trade-off:** Trusted publishing needs one account-side registration that repository access cannot supply. Pending live GPU, RunPod and notification checks remain explicit.
**Sources:** [TestPyPI guide](https://packaging.python.org/en/latest/guides/using-testpypi/), [pending trusted publishers](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/).
**Interview one-liner:** "I kept the private repository private and treated the public test package as a separate, verifiable release step."

## D-059: Four small, verifiable contributor tickets
**Date:** 2026-12-06  **Phase:** 6
**Context:** The specification requests three to five real good-first-issue tickets.
**Options:** (a) four bounded examples/documentation/scenario improvements (b) include a new provider adapter with API research and safety tests.
**Decision:** Mithun chose (a): an optional systemd example, an additional scenario, log rotation guidance, and a Prometheus example. Create actual GitHub issues with clear scope and acceptance checks.
**Why:** These are useful contributions a newcomer can review without cloud credentials or implementing destructive provider operations.
**Trade-off:** Vast and other adapters remain separate future work, not starter-sized promises or Phase 6 implementation.
**Interview one-liner:** "Good first issues should have a small scope and an observable finish line."

## D-060: Explicit, isolated trusted publishing
**Date:** 2026-12-06  **Phase:** 6
**Context:** Phase 6 specifies trusted publishing, TestPyPI acceptance and version 0.1.0; it does not require an automatic production upload.
**Options:** (a) explicit index choice with a separate build and OIDC publish job (b) publish automatically on every version tag.
**Decision:** Implement the authorized release as an explicit workflow dispatch, defaulting to TestPyPI from main. Production additionally requires a matching version tag. Only the isolated publisher job can request OIDC tokens. Use the official publisher action at its verified immutable v1.14.3 commit. TestPyPI's named environment allows main only. This is a release implementation choice, not new permission to publish production.
**Why:** The reviewed artifacts cross the publishing boundary without exposing build/test code to index credentials. Normal frequent commits cannot accidentally upload anything.
**Trade-off:** The owner must register the exact account-side publisher; a different filename/environment does not authenticate. Dependencies for acceptance come from PyPI separately; idlestop alone comes from TestPyPI, avoiding mixed-index resolution. Source archives omit internal phase/planning/benchmark material while retaining runtime source, tests and public guides.
**Sources checked 2026-12-06:** [publisher action](https://github.com/pypa/gh-action-pypi-publish), [trusted publishing](https://docs.pypi.org/trusted-publishers/using-a-publisher/), [pending publishers](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/), [TestPyPI installation](https://packaging.python.org/en/latest/guides/using-testpypi/), [GitHub environments](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments).
**Interview one-liner:** "Publishing is an explicit step using reviewed artifacts and short-lived identity, not something a normal push can trigger."

## D-061: Verify installed release paths without claiming live hardware acceptance
**Date:** 2026-12-06  **Phase:** 6
**Context:** TestPyPI acceptance must prove an ordinary install in a fresh container. The earlier user-approved live GPU/RunPod/phone checks are still pending, and local Docker became unresponsive after a recorder build exhausted disk space.
**Options:** (a) fresh CI containers, actual installed commands and explicit synthetic prerequisites (b) wait for local Docker repair before continuing release checks.
**Decision:** Use (a). Build-time downloads are separate from rootless runtime with external networking disabled. Compare the TestPyPI wheel hash with the reviewed build before installing it. Exercise the literal README demo and provider quickstart commands, real background processes, config, storage and controls; mark GPU/provider fixtures synthetic and forbid every provider action. Record the actual CLI GIF using official checksum-verified VHS 2.0.0 on a fresh runner. The RunPod startup example only accepts dry-run stop-mode config and preserves the caller's application arguments.
**Why:** This proves distribution, entry points and documented command syntax using the intended installed artifact and isolated local effects.
**Trade-off:** Real driver compatibility, metadata/permissions, template services, mount persistence and shutdown still need the manual checks. A passing container does not replace them. The GIF/linked guides remain behind private GitHub access; TestPyPI's downloaded package is public. Local disk/engine trouble is bypassed with fresh runners, without deleting unrelated images or restarting shared services.
**Sources checked 2026-12-06:** [VHS](https://github.com/charmbracelet/vhs/tree/v2.0.0), [TestPyPI dependency isolation](https://packaging.python.org/en/latest/guides/using-testpypi/), [RunPod startup behavior](https://docs.runpod.io/pods/templates/create-custom-template#step-4-configure-container-startup-behavior), [RunPod environment variables](https://docs.runpod.io/pods/templates/environment-variables), [Twine 7.0.0](https://github.com/pypa/twine/releases/tag/7.0.0).
**Interview one-liner:** "I tested the package people actually install, and labeled simulated cloud prerequisites instead of treating them as a real shutdown test."

## D-062: Register the missing TestPyPI publisher after inspecting the account
**Date:** 2026-12-06  **Phase:** 6
**Context:** Two trusted-publishing attempts returned `invalid-publisher`. After the owner signed in and verified the primary email, the account page showed no active or pending publisher. There was no saved entry to correct.
**Options:** (a) have the owner register the pending publisher manually (b) approve the agent submitting the exact prepared registration.
**Decision:** Mithun explicitly approved (b) at submission time. Register project `idlestop`, owner `MrMithun101`, repository `idlestop`, workflow filename `release.yml`, environment `testpypi`. The saved pending row was visibly verified with those exact values, then only the failed publishing job and dependent acceptance were retried using the original reviewed artifacts.
**Why:** A valid workflow identity needs a matching account-side trust entry. Changing package code or creating a permanent API token would not repair a missing publisher.
**Trade-off:** This grants the specified workflow publishing authority for the TestPyPI project. Account activation and the explicit grant required owner involvement. TestPyPI upload acceptance remains separate from real GPU/provider validation and from any production PyPI release.
**Sources:** [Creating a project with a pending publisher](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/), [token-minting errors](https://docs.pypi.org/trusted-publishers/troubleshooting/#token-minting), and the authenticated TestPyPI publisher page (private account details are not stored).
**Interview one-liner:** "I traced a valid-token failure to a missing trust registration, then retried the same reviewed package after the owner approved that exact grant."

## D-063: Phase 7 completes the four bounded starter issues
**Date:** 2026-12-06  **Phase:** 7
**Context:** The original specification ends at Phase 6. Mithun approved Phase 6 and selected a new Phase 7 scope before implementation.
**Options:** (a) complete starter issues #1–#4 (b) add the deferred Vast adapter (c) prepare production publication and live acceptance.
**Decision:** Mithun chose (a): optional user-level systemd example, staggered two-GPU scenario, safe JSONL rotation guidance, and validated PromQL examples. He also chose unpublished version `0.1.1.dev7` over preparing stable `0.1.1`. No upload, production release or live provider action is included. Stop with a Phase Report before Phase 8.
**Why:** These are bounded improvements with existing observable acceptance criteria and no need for cloud credentials.
**Trade-off:** New examples need platform/tool-specific verification, while real GPU/provider acceptance and Vast remain separate. The existing published 0.1.0 artifacts are unchanged.
**Interview one-liner:** "After the original release plan ended, I got an explicit scope for the next phase and finished four independently verifiable improvements."

## D-064: Operator examples stay opt-in and preserve unknowns
**Date:** 2026-12-06  **Phase:** 7
**Context:** The four selected issues add examples and a workload fixture, without changing enforcement or exporter API 1.
**Options:** (a) opt-in files with real syntax/behavior checks (b) automatic service/rotation/rule installation.
**Decision:** Implement (a). The user unit uses a foreground monitor and refuses enforcing/terminate config; a verifier adapts paths in a temporary unit, invokes real systemd-analyze and exercises mock processes without installing a service. Rotation uses rename/create, mode 0600, no compression and indefinite archives; the operator chooses cleanup. PromQL examples use five-minute rates, explicit health/price availability and counter-epoch continuity. Test with official promtool 3.16.0 and the existing rootless image. These example values are illustrative, not new daemon defaults or product API promises.
**Why:** Examples should expose their limits and be verifiable without credentials. A still-open log reader does not follow a new filename; a priced subtotal does not establish full cost, and missing/stale measurements do not establish zero use.
**Trade-off:** A real user manager and archive cleanup remain operator responsibilities. Rule output is withheld across unhealthy/unknown/epoch boundaries; window estimates use Prometheus extrapolation. The staggered fixture reports partial-GPU evidence separately while machine waste and actions remain zero. No installed unit, rotation schedule, cloud action, alert delivery, release upload or new runtime dependency is added.
**Sources checked 2026-12-06:** [systemd services](https://www.freedesktop.org/software/systemd/man/latest/systemd.service.html), [execution](https://www.freedesktop.org/software/systemd/man/latest/systemd.exec.html), [user unit paths/specifiers](https://www.freedesktop.org/software/systemd/man/latest/systemd.unit.html), [analyzer](https://www.freedesktop.org/software/systemd/man/latest/systemd-analyze.html), [logrotate](https://github.com/logrotate/logrotate/blob/main/logrotate.8.in), [Prometheus rules](https://prometheus.io/docs/prometheus/latest/configuration/recording_rules/), [query functions](https://prometheus.io/docs/prometheus/latest/querying/functions/), [operators](https://prometheus.io/docs/prometheus/latest/querying/operators/), [rule tests](https://prometheus.io/docs/prometheus/latest/configuration/unit_testing_rules/).
**Interview one-liner:** "I tested the real tools and file-descriptor boundaries while keeping operator examples separate from the tool's safety policy."

## D-065: Phase 8 adds the deferred Vast.ai adapter
**Date:** 2026-12-07  **Phase:** 8  **Status:** Confirmed by Mithun
**Context:** The original specification ended at Phase 6; the four Phase 7 starter issues are complete and approved.
**Options:** (a) Vast.ai support with official research, mocked verification and a manual acceptance checklist (b) production release/live acceptance (c) another scoped improvement.
**Decision:** Mithun selected (a), using unpublished `0.1.1.dev8`. No real cloud action or upload is authorized in this phase. Stop with a Phase Report before Phase 9.
**Why:** The deferred provider can use the existing enforcement gates without cloud credentials during development.
**Trade-off:** Mocked contract/safety tests cannot establish live permissions, storage persistence, billing effects or physical shutdown. TestPyPI 0.1.0 stays unchanged.
**Interview one-liner:** "I scoped a new phase explicitly and kept simulated provider acceptance separate from real cloud operations."

## D-066: Pin Vast to local identity and explicit environment credentials
**Date:** 2026-12-07  **Phase:** 8  **Status:** Confirmed by Mithun
**Context:** Vast documents a per-instance credential and local container identity; broad account-key discovery would widen authority.
**Options:** Credential: (a) `CONTAINER_API_KEY`, configurable by environment-variable name (b) default account-wide `VAST_API_KEY`. Detection: (a) valid numeric `CONTAINER_ID` plus nonempty `VAST_CONTAINERLABEL` (b) explicit Vast only.
**Decision:** Mithun chose (a) for both. Auto detection uses both markers without network traffic; explicit `provider: vast` requires local ID but not the label. Pin that ID when constructing the adapter. Never fall back to account keys, key files, remote target configuration or visible `GPU_COUNT` as authoritative assignment.
**Why:** Runtime identity confines an action to the instance running the collector, while the API's assigned `num_gpus` supports the existing complete-inventory gate.
**Trade-off:** Custom images/shells missing runtime variables need targeted environment setup. A successful GET proves read access only; mutation permission needs the manual acceptance check.
**Sources checked 2026-12-07:** [Docker environment](https://docs.vast.ai/guides/instances/docker-environment), [API keys](https://docs.vast.ai/guides/reference/api-keys), [show instance](https://docs.vast.ai/api-reference/instances/show-instance).
**Interview one-liner:** "I use the local instance identity and a named environment credential, without discovering broader credentials or guessing the complete GPU allocation."

## D-067: Vast actions fail closed and report acceptance conservatively
**Date:** 2026-12-07  **Phase:** 8  **Status:** Implemented within the approved safety scope
**Context:** Vast's single-instance response is an object, its stop and destroy operations differ, and desired state cannot establish physical shutdown.
**Options:** (a) single pinned target, fresh read checks and strict acknowledgements (b) list/search discovery, broad response coercion or shutdown inferred from missing/desired state.
**Decision:** Implement (a). Use GET/PUT/DELETE on the fixed console host; PUT sends only `state: stopped`, DELETE is separately gated termination. Follow the pinned official CLI's trailing-slash paths; the API reference spells them without a slash. Redirects are refused. Require a matching integer ID, valid assigned count when supplied and all four lifecycle fields `running` before a new send. Missing count uses the existing independently declared full-UUID gate; local GPU_COUNT is not trusted. HTTP 200 plus boolean `success: true` means request acceptance only. After our own ambiguous stop attempt, intended `stopped` may reconcile acceptance without another PUT. A 404 never proves successful destruction. No stop-to-destroy fallback, account key discovery or raw response logging.
**Why:** These checks preserve the existing all-GPU, warning, hook, controls, retry and explicit-termination boundaries while allowing documented Vast operations.
**Trade-off:** Conservative lifecycle checks may block unfamiliar valid provider states. Read checks cannot establish mutation permission; real identity, permissions, storage, restart and billing need the pending user-run checklist. Container scope does not claim VM/serverless support. Accepted estimates retain the approved cap and acceptance-date attribution; none is measured savings.
**Sources checked 2026-12-07:** [show](https://docs.vast.ai/api-reference/instances/show-instance), [manage](https://docs.vast.ai/api-reference/instances/manage-instance), [destroy](https://docs.vast.ai/api-reference/instances/destroy-instance), [official CLI instance operations](https://github.com/vast-ai/vast-cli/blob/fbbe4c2b6058dc0908a0681bc593b62ae609133c/vastai/api/instances.py), [official CLI HTTP client](https://github.com/vast-ai/vast-cli/blob/fbbe4c2b6058dc0908a0681bc593b62ae609133c/vastai/api/client.py), [storage/lifecycle](https://docs.vast.ai/guides/instances/manage-instances).
**Interview one-liner:** "A provider acknowledgement tells me the request was accepted; I keep identity, inventory and billing evidence separate from that acknowledgement."

## D-068: Phase 9 audits safety and reliability before another release
**Date:** 2026-12-07  **Phase:** 9  **Status:** Confirmed by Mithun
**Context:** Phase 8 is approved, the original specification ends at Phase 6, and all four starter issues are closed.
**Options:** (a) safety/reliability audit, confirmed fixes, regression tests and resource verification (b) stable 0.1.1/TestPyPI release (c) live disposable-GPU acceptance.
**Decision:** Mithun selected (a), with unpublished `0.1.1.dev9`. Audit enforcement/provider/process boundaries, fix reproducible issues and verify the applicable resource limits. No real cloud actions or package uploads. Keep small, frequent commits and stop with a Phase Report before Phase 10.
**Why:** Existing acceptance covers many normal and failure paths; a focused audit can test the boundaries before preparing another public package.
**Trade-off:** Automated/mocked verification still cannot establish real GPU compatibility, permissions, shutdown, storage or billing. Existing user-run live checklists remain pending.
**Interview one-liner:** "I chose a bounded reliability review before another release, with regression evidence for every confirmed fix."

## D-069: Repair confirmed failures at existing safety boundaries
**Date:** 2026-12-07  **Phase:** 9  **Status:** Implemented within the approved audit scope
**Context:** Regression experiments reproduced malformed count coercion, inconsistent GPU evidence checks, a UTF-8 secret-prefix leak and unknown GCP disk data bypassing the Local SSD guard.
**Options:** (a) repair the existing fail-closed/privacy rules and add regressions (b) broaden provider capabilities or change idle/cost policy.
**Decision:** Implement (a). Require a positive integer provider count even at the common inventory boundary; a full UUID declaration cannot override malformed supplied counts. Share finite utilization/memory and unique observed-inventory checks across detection, setup, diagnosis and attribution. Required keep-alive visibility must be available for doctor/NOOP to pass. Redact raw captured bytes before UTF-8 decoding so truncation inside a character cannot reveal a known credential prefix. Reject missing/malformed GCP disk lists and unknown disk types while respecting its documented default PERSISTENT type when omitted from a disk object. Benchmark output distinguishes loaded source version from potentially stale distribution metadata.
**Why:** These repairs make the approved unknown-data, storage and redaction policies consistent at the points where evidence is accepted. They add no provider authority or idle/cost rule.
**Trade-off:** Malformed evidence now withholds setup success, findings and attributed time. Known secret values are still only those recognized/configured at hook launch; arbitrary user code can print unrecognized secrets. Explicit GCP disk metadata is required; unfamiliar provider responses need investigation.
**Sources checked 2026-12-07:** [GCP instance disk schema](https://docs.cloud.google.com/compute/docs/reference/rest/v1/instances/get) documents SCRATCH/PERSISTENT and the default PERSISTENT type. Other fixes concern local Python validation and byte handling, with no new cloud API claim.
**Interview one-liner:** "I reproduced boundary failures before fixing them, and made every consumer agree on what counts as valid evidence."

## D-070: Bound response-body progress alongside inactivity timeouts
**Date:** 2026-12-07  **Phase:** 9  **Status:** Confirmed by Mithun
**Context:** A peer sending small chunks can exceed an inactivity timeout indefinitely while occupying a worker, up to its byte cap. The current timeouts were explicitly documented as per-operation inactivity limits.
**Options:** (a) add a three-second elapsed body-reading budget (b) keep inactivity-only behavior (c) assess a stricter cancellable HTTP implementation and its memory cost.
**Decision:** Mithun chose (a) for provider JSON, GCP authentication and Slack acknowledgement validation. Keep existing inactivity/size limits and check elapsed time between body chunks and at final EOF. Provider delivery remains unknown on body timeout, so any permitted retry first rechecks target/state. Slack records a categorical failure without an automatic resend. No new asynchronous stack, helper process or runtime dependency is introduced.
**Why:** Continuous body progress must not keep a worker occupied indefinitely, and an incomplete acknowledgement must not become an accepted action or notification.
**Trade-off:** A valid but slow body can fail. This is not a hard total request deadline: it cannot interrupt DNS, headers, decoding already in progress or an in-progress socket read. SDK helpers retain their independent parent timeout. Discord/ntfy do not consume response bodies, so this change adds no body wait to those sends.
**Sources checked 2026-12-07:** [HTTPX timeouts](https://www.python-httpx.org/advanced/timeouts/) distinguishes connect/read/write/pool inactivity limits and per-chunk read waits. Shared body-reader code links this source.
**Interview one-liner:** "I bounded progress through a response body while stating exactly which blocking phases that clock check cannot interrupt."

## D-071: Phase 10 prepares and publishes stable 0.1.1 to TestPyPI
**Date:** 2026-12-07  **Phase:** 10  **Status:** Confirmed by Mithun
**Context:** Phase 9 is approved. Its final runtime has ten-minute resource evidence; the earlier thirty-minute checkpoint predates some repairs. The release installer still pins historical 0.1.0.
**Options:** (a) stable 0.1.1, final-runtime benchmark and TestPyPI publication (b) stable release preparation/benchmark without upload (c) unpublished resource verification only.
**Decision:** Mithun chose (a), explicitly authorizing the publicly downloadable TestPyPI 0.1.1 package while GitHub stays private. Prepare reviewed artifacts, make acceptance version-aware, measure the final installed runtime for thirty real minutes, publish through the existing trusted publisher only after checks pass, and verify a fresh-container TestPyPI install. No production PyPI or live provider action. Keep frequent small commits and stop with a Phase Report before Phase 11.
**Why:** This verifies the actual release artifact and installation path after the provider and reliability work.
**Trade-off:** TestPyPI contents are public and uploaded versions cannot be replaced. Synthetic telemetry/HTTP still cannot prove hardware compatibility, mutation permissions, storage, shutdown or billing outcomes.
**Sources checked 2026-12-07:** [trusted publishing](https://docs.pypi.org/trusted-publishers/using-a-publisher/), [TestPyPI dependency isolation](https://packaging.python.org/en/latest/guides/using-testpypi/).
**Interview one-liner:** "I release the reviewed artifact only after its installed runtime passes, and then independently verify the package downloaded from the test index."

**Outcome:** Stable 0.1.1 published successfully through [release run 47767593363](https://github.com/MrMithun101/idlestop/actions/runs/47767593363). Its exact installed wheel passed 1800.28 seconds at 0.02835% CPU and 42.4 MB peak RSS; fresh TestPyPI container acceptance and independent public wheel/source hash checks passed. Historical 0.1.0 is unchanged. See the [Phase 10 Report](docs/reports/phase-10.md). Stopped before Phase 11.

## D-072: Benchmark and install the same reviewed release wheel
**Date:** 2026-12-07  **Phase:** 10  **Status:** Implemented within the approved release scope
**Context:** The historical installer pins 0.1.0, and a checkout benchmark alone cannot establish the exact wheel's installed behavior.
**Options:** (a) reuse the isolated release image, manifest and trusted-publishing workflow (b) benchmark a source checkout and independently resolve another index copy at installation.
**Decision:** Implement (a). The manifest selects the version/filename; TestPyPI downloads only idlestop, checks its SHA-256 and metadata, and installs that same local file without index access. Dependencies remain separately sourced from PyPI. Verify installed wheel files before imports and before/after a real-clock, thirty-minute monitor run in the fresh rootless Linux image, with external networking/capabilities disabled. Recompute CPU percentage and verify RSS evidence. A short CI smoke explicitly has no release-gate pass. Only a successful full gate permits the separate existing OIDC publisher job; then a fresh image downloads and verifies the published wheel. Save resource and acceptance artifacts with their source revision and hashes.
**Why:** This binds performance, installation and publication to reviewed bytes, without relying on development metadata or redownloading an unchecked copy for execution.
**Trade-off:** Publication waits for thirty real minutes, and valid resource failure blocks the upload. The measured workload is one synthetic GPU with default diagnosis, not real driver/provider acceptance or a worst-case scaling guarantee. The benchmark sampler and optional helpers/exporter are separate from the monitor budget. The publisher's existing project/owner/repository/workflow/environment identity stays unchanged.
**Sources checked 2026-12-07:** [TestPyPI installation/dependency isolation](https://packaging.python.org/en/latest/guides/using-testpypi/), [isolated trusted publishing](https://docs.pypi.org/trusted-publishers/using-a-publisher/). The image and release scripts preserve these source links and explicit index boundaries.
**Interview one-liner:** "I prove the installed wheel matches what I reviewed, measure it, publish those bytes, and verify the index download matches again."

## D-073: Phase 11 verifies upgrades and interrupted-run recovery
**Date:** 2026-12-07  **Phase:** 11  **Status:** Confirmed by Mithun
**Context:** Stable 0.1.1 is published on TestPyPI; the original specification ends at Phase 6 and no Phase 11 scope was recorded.
**Options:** (a) upgrade/recovery verification and fixes (b) disposable live GPU/provider acceptance (c) production-release readiness review without publication.
**Decision:** Mithun chose (a), with unpublished `0.1.2.dev11`. Verify upgrading existing databases, exercise interrupted runs, fix confirmed failures with regressions, and document backups and rollback. Keep small, frequent commits and deliver a Phase Report before any Phase 12 work. No package upload or live cloud action.
**Why:** A successful fresh install does not establish that retained history and pending work survive upgrades or interruptions safely.
**Trade-off:** Controlled process failures and synthetic histories cannot prove resilience to every filesystem, hardware failure or provider outcome. Existing live acceptance remains pending. Published 0.1.0 and 0.1.1 artifacts stay unchanged.
**Interview one-liner:** "After verifying a clean install, I tested the state users already have and what happens when a run stops unexpectedly."

**Outcome:** Phase 11 completed in unpublished 0.1.2.dev11 with 39 new recovery checks, 675 passing tests and all eight [final CI jobs passing](https://github.com/MrMithun101/idlestop/actions/runs/47866784453). Actual published-wheel upgrade and isolated rollback checks preserved the expected history. See the [Phase 11 Report](docs/reports/phase-11.md). No package upload or live cloud action; stopped before Phase 12.

## D-074: Replay committed events after an interrupted JSONL append
**Date:** 2026-12-07  **Phase:** 11  **Status:** Implemented within the approved recovery scope
**Context:** Regression tests reproduced a pending SQLite event being joined to an unterminated JSONL tail, then marked mirrored although the resulting line could not be decoded. Invalid UTF-8 in an existing log also aborted the log reader.
**Options:** (a) preserve existing bytes, separate the next event and serialize outbox batches (b) truncate or rewrite the event file during recovery.
**Decision:** Implement (a). Take SQLite's write reservation before selecting pending events, preserve a torn tail and add a newline before appending full UTF-8 records. Flush/fsync before acknowledging the batch. The log reader replaces invalid UTF-8 and skips structurally incomplete records with its existing categorical message. Do not rewrite old log evidence. No schema change, external file cleanup, provider call or notification retry is added.
**Why:** A committed database event must remain independently readable when replayed, and simultaneous cooperating connections must not select the same pending batch before either acknowledges it.
**Trade-off:** The mirror remains at least once: a crash after the append/fsync and before acknowledgement can produce duplicate complete records. SQLite remains the retained event source; partial JSONL lines are not reconstructed. Write reservation spans fsync and can block other writers up to their existing timeout. Older binaries and arbitrary external writers do not follow this serialization.
**Sources checked 2026-12-07:** [SQLite IMMEDIATE transactions](https://www.sqlite.org/lang_transaction.html#immediate) documents the single writer and early write reservation. The original and repaired byte-boundary failures were exercised locally; no atomicity across SQLite and a separate file is claimed.
**Interview one-liner:** "I keep the damaged fragment as evidence and replay the committed event on its own line, while acknowledging the unavoidable duplicate-delivery window."

## D-075: Verify upgrades and restore snapshots into a separate home
**Date:** 2026-12-07  **Phase:** 11  **Status:** Implemented within the approved upgrade/recovery scope
**Context:** Fresh-install checks do not cover older retained schemas, uncommitted DDL, committed WAL pages, stale pidfiles or pending external claims. A package downgrade alone cannot undo data migrations.
**Options:** (a) freeze historical schema inputs and test transactional recovery; document checked snapshots and new-home restoration (b) add automatic reverse migrations or replace the current home during rollback.
**Decision:** Implement (a). Freeze schema 1–6 statements from the published 0.1.0 source independently of current constants. Exercise errors and real SIGKILL before migration commit, fsync/acknowledgement interruption and restart of an abruptly killed offline monitor. Execute the exact guide's SQLite backup/restore blocks against committed WAL data, checking hashes/integrity, permissions, missing inputs and refusal to overwrite an existing home. The operator-owned restored config disables enforcement, provider selection/metadata detection and dry-run notifications. Retain the original home and prior environment; no runtime backup command, automatic downgrade or schema change is added.
**Why:** Testing fixed historical inputs avoids silently changing the upgrade test when a migration changes. A separate restored home makes rollback inspectable while preserving post-upgrade evidence.
**Trade-off:** Restoration loses post-snapshot increments/controls/history and can reset metrics. Checksums do not authenticate a mutable backup manifest. Config/log copies require quiesced writers for a common operational boundary; archived logs/checkpoints need separate backups. Tested process failures are not a guarantee against power loss, unsupported filesystems or arbitrary corruption. Pending external claims are not retried, and their real effects need independent reconciliation.
**Sources checked 2026-12-07:** [SQLite online backup](https://www.sqlite.org/backup.html), [Python Connection.backup](https://docs.python.org/3.9/library/sqlite3.html#sqlite3.Connection.backup), [WAL filesystem/persistence requirements](https://www.sqlite.org/wal.html), [transaction rollback](https://www.sqlite.org/lang_transaction.html). The [operator guide](docs/upgrading.md) links these contracts and states its limits.
**Interview one-liner:** "I test old state as fixed input, kill processes at commit boundaries, and roll back into a new home so the evidence stays available."

## D-076: Phase 12 prepares a RunPod-first supervised beta
**Date:** 2026-12-07  **Phase:** 12  **Status:** Confirmed by Mithun
**Context:** Automated acceptance remains simulated. Published 0.1.1 lacks the Phase 11 recovery fixes, while private repository guides are inaccessible to unauthenticated testers.
**Options:** (a) 0.1.2b1 on TestPyPI with bundled self-contained docs and an offline bundle (b) private wheel/docs bundle only. Live execution: an agent-accessible disposable pod or user-run trial with sanitized results.
**Decision:** Mithun chose (a), keeping GitHub private, and will run the live steps and return sanitized observations. Include the recovery fixes, pin the candidate, prepare the shortened RunPod sequence followed by normal-default workloads, and provide feedback/onboarding material for three to five supervised dry-run testers. Publish through the existing checked TestPyPI workflow. No production PyPI, repository visibility change, unsupervised enforcement, provisioning or agent-run cloud action is authorized here. Keep small commits and report preparation separately from pending live/independent-user outcomes.
**Why:** A reproducible package and accessible instructions make external validation possible, while observed hardware/provider/user outcomes must stay distinct from mocks and preparation.
**Trade-off:** TestPyPI files are public and versions are immutable. Preparation/publication does not complete live acceptance or recruit testers. The user must supply actual phone/console/persistence/workload observations; package changes after review need a new candidate version.
**Interview one-liner:** "I made the tested candidate and instructions accessible, then required real workload and user evidence before widening support claims."

## D-077: Ship the beta manual with the reviewed wheel
**Date:** 2026-12-07  **Phase:** 12  **Status:** Implemented within the approved beta-access choice
**Context:** Private repository links are not an onboarding path for unauthenticated testers. The approved candidate needs accessible instructions without a new website or service.
**Options:** (a) self-contained static manual in the wheel plus a shareable offline archive (b) require private repository membership or deploy a separate public documentation site.
**Decision:** Implement (a), as approved with D-076. Generate HTML from an explicit reviewed public-guide/example list, with internal links, embedded styles, no scripts/remote images and a restrictive resource policy. Include an entry Markdown guide and source-hash manifest. Pin the development-only Markdown renderer; no runtime renderer, telemetry, server or new CLI command is added. Verify generated freshness in CI/release and the manual's presence/version in installed-wheel acceptance. Build an exclusive-create ZIP from one reviewed wheel/source pair, with runtime requirements, docs, checksums and a local verifier. Bind it to a clean reviewed revision and record the ZIP hash separately for forwarding.
**Why:** Testers can read the manual from an installed package or by extracting the public wheel, and the owner can share the exact reviewed bundle without opening GitHub.
**Trade-off:** Optional source/internal references still need repository access and are labeled accordingly. A bundled manual is a snapshot; actual live/tester outcomes remain pending until returned and cannot be retroactively changed inside an accepted package. Checksums detect accidental modification, not a rewritten manifest. The owner must forward the bundle/invitation; private CI artifacts alone do not onboard strangers.
**Sources checked 2026-12-07:** [Markdown renderer tokens and configuration](https://markdown-it-py.readthedocs.io/en/latest/using.html), [separate TestPyPI/dependency installation](https://packaging.python.org/en/latest/guides/using-testpypi/), [RunPod stop/start/storage](https://docs.runpod.io/pods/manage-pods), [local volume versus network/global storage](https://docs.runpod.io/pods/storage/types). Live GPU/driver/template behavior is still unobserved; the pinned owner-run checklist explicitly records it.
**Interview one-liner:** "I package the instructions with the exact tested bytes, so private GitHub access is not a hidden prerequisite for beta users."
