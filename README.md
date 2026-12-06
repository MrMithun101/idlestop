# idlestop

At a hypothetical $2/hour, eight forgotten GPU hours cost an estimated $16.
idlestop watches rented GPUs, reports idle waste, and sends configured warnings before more money slips away.

**Phase 5: Prometheus metrics and opt-in numeric UID attribution alongside workload findings, costs, notifications and explicit enforcement.** Dry run remains the default. `0.1.0.dev5` is an unpublished development build. Real GPU/provider/phone acceptance remains a user-run check; automated tests use synthetic data and mocked provider actions.

Try the offline demo on Mac or Linux, without a GPU, from this checkout:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
idlestop demo --price 2
```

The live display replays ten simulated hours in about 30 seconds. At the explicitly supplied hypothetical $2/hour, this scenario reports **$15.00 estimated qualified-idle waste** and **$14.67 estimated would-have-saved** after the cancel window. It never reads your notification config, sends HTTP, executes hooks, or calls a provider. `--seconds 0` removes display delays. `--provider runpod` explicitly uses the sourced estimate for the scenario's GPU model; no price is assumed otherwise.

On a Linux NVIDIA machine or inside a container, after installing:

```sh
idlestop init
idlestop doctor
idlestop start
idlestop status
idlestop report --today
```

No root or systemd is needed. `start` backgrounds the daemon; `start --foreground` keeps it attached. **`idlestop stop` stops monitoring, not the machine.** It cannot recall a provider request already dispatched.

`init` offers a published price when the provider/model matches, accepts your actual whole-machine USD/hour price, configures a safety hook, and can test an explicitly selected Slack, Discord, or ntfy channel. It asks only for the environment-variable name, never the secret value. `init --yes` sends nothing unless notification flags explicitly select channels. An existing config is never overwritten, and no repeat test is sent on refusal.

See [notification setup and the real-GPU ntfy checklist](docs/notifications.md). On RunPod, check workspace persistence and filesystem locking before choosing `IDLESTOP_HOME=/workspace/.idlestop`.

## Explicit enforcement

Review [safety](docs/safety.md), [provider/storage behavior](docs/providers.md), and the [disposable RunPod checklist](docs/manual-runpod-check.md) first:

```sh
idlestop doctor --check-provider
idlestop test-stop
idlestop start --enforce
idlestop cancel
idlestop pause 2h
```

`test-stop` calls the provider with `dry=True`, but **runs your real configured safety hook**. It shows/skips the configured countdown by default; `--wait-cancel-window` can also test the wait. It never executes a Generic stop/terminate command. Real enforcement requires complete assigned GPU visibility, idle qualification, a warning, the full ten-minute cancel window, a successful hook by default, and fresh telemetry/controls before each attempt. Activity, unknown data, cancel or pause resets qualification. At most three cloud attempts use 1/2-second backoff with state reconciliation; Generic commands are not blindly retried.

Termination additionally needs `action.mode: terminate` and `--i-understand-terminate-deletes-data` on every start. That acknowledgement alone does not enable enforcement. Generic uses separate stop/terminate commands. `start --mock --enforce` is refused. Vast remains the separate planned Phase 3b.

RunPod stop clears container disk and retains billable volume/network storage; keep checkpoints on verified persistent storage. AWS/GCP can retain billable disks/IPs, and storage semantics differ. A local `STOPPED` state means **request accepted**, not externally confirmed shutdown. Remote notifications are best-effort; sampling cannot eliminate all between-sample races.

## Estimated costs and reports

```sh
idlestop start --price 2.50
idlestop report --week
idlestop report --all --json
idlestop report --all --price 3.00
```

`start --price` applies to that run only. The order is CLI price → configured whole-machine price → provider-specific published per-GPU estimate → an explicitly sourced default if present → unknown. CLI/config prices are **never multiplied by GPU count**. The bundled catalog currently has eight verified RunPod model/variant estimates, with sources and dates; unsupported providers/variants stay unknown. No runtime price fetches occur.

Reports preserve each idle period's price snapshot. `report --price` is a labeled **what-if** calculation and does not rewrite history. “Today” begins at the CLI host's local midnight; “week” is the trailing 168 hours; “all” means retained observed history.

Waste counts observed IDLE/WARNING time after qualification, excluding hook/stop execution. Dry-run would-have-saved begins after the recorded cancel window, assuming hook and stop success. Accepted stop requests receive capped **estimated savings forecasts**, attributed to acceptance date; unknown restart uses the recorded twelve-hour default cap. A later observed restart can revise duration without changing historical prices. These are not verified billing savings. Unknown totals remain unknown, with separate priced subtotals and unpriced time. See [cost math and JSON schema 2](docs/costs.md).

## Workload findings

Reports explain possible forgotten memory-holding processes, CPU-correlated data-loading bottlenecks, repeated short GPU bursts, and partial multi-GPU idleness. Each suggestion includes evidence from completed five-minute windows; it never changes enforcement. Try the positive examples offline:

```sh
idlestop demo forgotten_jupyter --seconds 0 --price 2
idlestop demo spiky_dataloader_bound --seconds 0 --price 2
idlestop demo multi_gpu_partial --seconds 0 --price 2
```

Partial-GPU dollars are a separate equal-share allocation using recorded prices and verified assigned inventory, never added to machine waste or savings. Unverified containers still get time findings. Historical diagnosis stores PID, fixed program category and numeric evidence, never command arguments or usernames. Missing/unverified owner PID mappings withhold CPU correlation. Short runs, older data and sampling gaps may yield no findings; suggestions are hypotheses, not profiler results. See [diagnosis rules, privacy and JSON fields](docs/diagnosis.md).

## Metrics and shared-server attribution

With a current monitor writing the selected home, run `idlestop exporter` in another terminal. It serves read-only metrics at **127.0.0.1:9877/metrics**, performs no live sampling/provider calls, and stops independently of the monitor. See the [stable metrics contract](docs/exporter.md) and [sample Prometheus config](docs/prometheus.yml). Explicit remote binds have no built-in authentication; keep access restricted.

Counters persist from the first Phase 5 observation through retention/restarts. Unpriced time keeps the full dollar metric unavailable, with separate priced subtotal/unpriced-time metrics. Stale or unknown telemetry never becomes zero load. An actual rootless Prometheus scrape is verified in CI using synthetic data and loopback only.

For report-only ownership evidence, explicitly set `attribution.enabled: true` and restart monitoring. Reports share observed idle-holder GPU time among verified numeric effective UIDs, with an unknown bucket for incomplete evidence. Defaults store no attribution rows. There are no per-user dollar charges or user labels in metrics. See [attribution, privacy and memory evidence](docs/attribution.md).

## How idle is detected

- Sample GPU compute and memory-controller utilization every 10 seconds. Both must be at or below 5%; allocated VRAM alone does not establish work.
- Every visible GPU must be idle. A busy GPU protects a partly idle machine.
- A 60-second RX+TX average of at least 5 MB/s, a configured process regex, a pause, or the 20-minute startup grace protects the machine.
- Qualify over a full 30-minute observed window: at least 95% idle samples, no continuous observed active stretch longer than 60 seconds. Current activity blocks an idle transition.
- Missing data, inventory gaps, unreadable required process lists, network warm-up, and missed sampling intervals block qualification. Unknown never means idle.

Grace and pauses discard actionable history. An idle boot therefore first qualifies after about 50 minutes with defaults. Any activity after IDLE starts a fresh window. Ten-second instantaneous sampling can miss work entirely between observations; the spiky scenario is tested at multiple offsets and one-second cadence.

## Local controls and state

Configuration lives in `$IDLESTOP_HOME/config.yaml`, default `~/.idlestop`. Every command supports `--home`: command-level > global > environment > default. See the [configuration reference](docs/configuration.md).

For an isolated background mock trial:

```sh
idlestop init --yes --home /tmp/idlestop-demo
idlestop start --mock training_then_forgotten --price 2 --home /tmp/idlestop-demo
idlestop pause 2h --home /tmp/idlestop-demo
idlestop resume --home /tmp/idlestop-demo
idlestop stop --home /tmp/idlestop-demo
```

`start --mock` uses real time and your selected home's config, including explicitly configured dry-run notifications. **`demo` always stays offline.** Controls are acknowledged at the next polling boundary: normally ten seconds, one second during a pending enforce flow, up to sixty during telemetry-error backoff when no hook cleanup is pending. Pauses persist; restart reapplies grace.

SQLite WAL stores minute machine/per-GPU summaries, cost snapshots, controls, notification attempts and action intents with daily retention. A crash-abandoned period ends at its last observed heartbeat, so downtime does not become waste. JSONL events have readable reasons; the append-only file needs operational rotation for long deployments. Full sampled command lines, provider credentials and endpoint values are not stored. Hook output is bounded and known secrets are redacted; arbitrary unrecognized secrets in user output cannot be guaranteed scrubbed. Container process names/users can be unavailable; enforcement independently verifies assigned GPU count or your full-machine declaration.

**No telemetry.** Default local-only auto detection with no channels makes no HTTP calls. Explicit provider selection or opted-in metadata permits its discovery/auth/API traffic. Local-only auto doctor needs `--check-provider` for credential checks; notification tests need `--test-notification`. SDK/auth libraries run in transient helpers so they do not inflate resident monitor memory. Helper and combined memory can exceed 60 MB transiently and are reported separately under the approved budget interpretation.

## Development and evidence

Python 3.9–3.12 are tested. Linux is the production target; Mac development uses mock telemetry. NVML is primary; SMI fallback is selected only if NVML initialization fails. Mid-run errors retry conservatively. Unsupported MIG utilization remains unknown.

```sh
python -m pip install -e '.[dev]'
ruff check src tests scripts
ruff format --check src tests scripts
mypy --strict src/
pytest --cov=idlestop --cov-report=term-missing
```

CI checks Python 3.9–3.12, individual detector/policy/cost coverage gates, packaging, and non-root containers with external runtime networking/capabilities disabled. Provider tests use mocked HTTP/auth, botocore Stubber and fake actions. A real Prometheus scraper uses only isolated loopback. Memory checks include diagnosis, attribution, the exporter, notifications and isolated SDK/auth; they are not fresh thirty-minute CPU measurements. The separate long-lived exporter adds memory; combined process footprints can exceed the monitor's 60 MB limit and are disclosed separately.

- [Phase 5 report](docs/reports/phase-5.md), [metrics](docs/exporter.md), [attribution](docs/attribution.md)
- [Phase 4 report](docs/reports/phase-4.md) and [diagnosis](docs/diagnosis.md)
- [Phase 3 report](docs/reports/phase-3.md)
- [Safety](docs/safety.md), [providers](docs/providers.md), [RunPod acceptance](docs/manual-runpod-check.md)
- [Phase 2 report](docs/reports/phase-2.md)
- [Notification setup and live ntfy checklist](docs/notifications.md)
- [Costs and report JSON](docs/costs.md)
- [Phase 1 report](docs/reports/phase-1.md) and [GPU checklist](docs/manual-gpu-check.md)
- [Decision log](DECISIONS.md), [approved plan](docs/phase-0-plan.md), [original specification](docs/build-spec.md)

[MIT License](LICENSE).
