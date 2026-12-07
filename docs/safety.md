# Enforcement safety

Dry run is the default. Review the action target, storage behavior, checkpoint hook and [provider guide](providers.md) before enabling a real stop on a machine you control. Start with a disposable instance and its manual checklist: [RunPod](manual-runpod-check.md) or [Vast](manual-vast-check.md). Vast stop preserves instance data but retains storage charges; destroy deletes data. Never infer shutdown or ended billing from SSH loss or an accepted request.

```sh
idlestop doctor
idlestop test-stop
idlestop start --enforce
```

`test-stop` is a provider NOOP setup check, but **runs your real configured hook**. It displays/skips the configured cancel window by default; add `--wait-cancel-window` to test waiting/cancellation too. It does not execute a Generic stop/terminate command or establish idle eligibility. Real enforcement always requires its own observed idle qualification and full cancel window. Ordinary dry-run start and the accelerated demo execute no hooks/provider mutations. `start --mock --enforce` is refused.

Doctor, NOOP, detection, diagnosis and attribution share finite GPU utilization/memory and unique observed-inventory validation. With configured process keep-alives, real setup checks also require GPU-owner and host-process visibility; unavailable visibility fails setup before a NOOP hook. Mock doctor keeps its synthetic evidence and does not probe real host processes. Setup checks still do not require idle load or a warmed-up network window, and cannot establish future stop eligibility.

## Conditions for a real request

- Observe every GPU assigned to the action target: compare provider count or an independently verified full-machine UUID declaration, with no conflicting count, missing/duplicate device, or unsupported MIG reading.
- Require all GPUs below both configured utilization thresholds and no network/process keep-alive. Missing data is active. A busy GPU protects the entire target.
- Honor startup grace and pause. Each ends with a fresh full idle window; the qualifying window alone does not authorize a request.
- Warn locally and attempt configured channels, then wait the complete cancel window (ten minutes by default).
- Cancel on any current activity, unknown telemetry, pause, or explicit cancel during warning, hook, preparation or retry. Discard qualification and clean up old effects before starting a new episode.
- Run the configured hook with timeout and default failure-abort behavior. After the hook and provider preparation, require later fresh samples. Recheck controls before and after durable action/audit writes. Stale observations expire.
- Reconcile provider state before retries. Use at most three total cloud attempts with 1/2-second backoff; failures are categorical and every dispatch is audited. Generic commands have no automatic retry.

Sampling/control cadence is at most one second during pending flow, or the shorter configured interval. Unknown telemetry backs off safely; hook cancellation cleanup remains responsive. A `STOP_FAILED` episode keeps monitoring without an automatic retry loop until activity/control resets it. An initial provider check failure blocks enforcement; fix setup and restart monitoring to recheck.

These checks cannot detect work that begins between samples or recall a cloud request already sent. A late acceptance after cancellation is logged as such. `STOPPED` in local policy means **request accepted**, not independently observed power-off. Connection loss alone is not shutdown proof.

## Controls

```sh
idlestop cancel
idlestop pause 2h
idlestop resume
idlestop stop
```

Cancel/pause abort pending work; resume ends a pause and rebuilds qualification. Controls are durable SQLite requests applied at the next polling boundary. `stop` stops the monitor and requests effect cleanup; it leaves the machine running unless a provider request was already dispatched. It cannot undo such a request.

## Hooks and secrets

Hooks run as the current user through `/bin/sh -c`, with closed stdin, a separate process group and bounded stdout/stderr capture. The default timeout is five minutes. A successful shell exit with a still-running background child is not hook success. Timeout/cancel cleans up the process group; a denied cleanup/visibility check is a failure, never silent success. Deliberately detached sessions and arbitrary user code are outside a process group's guarantee.

Known credential-like environment values and configured secret references are redacted from captured bytes before UTF-8 decoding and bounded display. This also removes known prefixes cut inside a multibyte character. Arbitrary output can contain unrecognized secrets; this was explicitly accepted in the approved plan. Write hooks that never print credentials and reference secrets through the environment. Hook command strings and raw provider/HTTP exceptions are not logged. Configure `on_hook_failure: continue` only if you explicitly accept proceeding after a failed checkpoint; default `abort` requires fresh qualification before another attempt.

## Notifications and persistence

Remote delivery is best-effort and is not a prerequisite for enforcement, as approved. Every transition is logged locally. Cooldowns are separate per channel/message kind, with one attempt per kind per idle period. Failed/uncertain delivery is not blindly retried. A stopping notification gets up to ten seconds to finish an attempt while sampling and cancellation continue; afterward failure remains nonfatal. An accepted notification can be lost when the provider immediately stops its sender.

SQLite schema 3 records price snapshots, controls, observed endpoints, notification attempts and action intents. Intent is persisted before dispatch. Restart abandons uncertain requests, reapplies startup grace and never blindly resumes a stop. Crash downtime does not become observed idle waste. Keep state on persistent storage with reliable local locking/WAL behavior. SQLite retention is implemented; the append-only JSONL audit file still needs operational rotation.

## Termination and dollar estimates

Default action is `stop`. Termination requires **both** `action.mode: terminate` and:

```sh
idlestop start --enforce --i-understand-terminate-deletes-data
```

The acknowledgement alone does not enable enforcement. Generic has a separate `terminate_command`. Back up data and review provider-specific deletion/disk behavior before selecting this action; no real termination was tested by the coding agent.

All dollars are estimated. Waste counts observed IDLE/WARNING time, excluding qualification and hook/stop execution. Accepted-request savings use the recorded price and cap, default twelve hours when restart is unknown. They are attributed to acceptance date and can be revised by a later observed restart; they are **not verified billing savings**. Failed/unknown delivery has no invented savings. See [costs](costs.md).

No telemetry is sent. Only explicitly permitted notification/provider/authentication traffic occurs. The resident monitor and transient helper memory are reported separately; aggregate helper memory can exceed the resident 60 MB limit under the approved interpretation. Hardware/provider/phone acceptance remains a user-run check; mocks do not establish it.

Phase 4 [diagnosis](diagnosis.md) observes and reports only. It never authorizes or cancels a stop, changes thresholds in the detector, runs a fix, sends an additional notification or queries cloud APIs. Missing CPU evidence withholds a possible bottleneck finding; enforcement still follows its independent unknown=active rules. Partial-GPU allocations require verified assigned inventory and remain separate from machine waste/savings. SQLite schema 4 adds redacted diagnosis windows without changing existing action audit records.

Phase 5 [metrics](exporter.md) and [UID attribution](attribution.md) also have no enforcement role. The exporter is an explicitly started, read-only foreground process with a loopback default; remote binds expose unauthenticated plaintext metrics and need restricted access. It neither starts a monitor nor runs a provider check. GPU load is omitted when stale/unknown, rather than presented as zero. Attribution is off by default; explicit opt-in stores numeric effective UIDs only, with unknown buckets when identity/owner/memory evidence is incomplete. No user charges or per-user metric labels are introduced. Schema 6 preserves existing action data and adds counters/UID aggregates without backfilling invented history.

## Event log archives

[JSONL rotation](log-rotation.md) is an operator-owned filesystem operation. It does not rotate SQLite/WAL, reset controls or change the idle policy. Restart a `logs --follow` reader after rename; the writer reopens the current path on its next batch. Archives retain potentially sensitive event/hook evidence.

## Upgrades and recovery

Use [verified snapshots and a separate restoration home](upgrading.md). Preserve the current home and previous environment; never delete WAL files or edit schema-version rows to force a downgrade. The restored example disables provider actions and dry-run notifications. A restarted monitor reapplies grace and does not replay uncertain pre-crash external work.
