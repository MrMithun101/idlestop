# idlestop

At a hypothetical $2/hour, eight forgotten GPU hours cost an estimated $16.
idlestop watches rented GPUs, reports idle waste, and sends configured warnings before more money slips away.

**Phase 2: dry-run detection, estimated costs, reports, and opt-in notifications.** This version cannot stop a machine or execute a hook. Enforcement/providers arrive in Phase 3. `0.1.0.dev2` is a development build and has not been published to PyPI.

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

No root or systemd is needed. `start` backgrounds the daemon; `start --foreground` keeps it attached. **`idlestop stop` stops monitoring and leaves the machine running.** All enforce/terminate requests are rejected in this phase.

`init` offers a published price when the provider/model matches, accepts your actual whole-machine USD/hour price, and can test an explicitly selected Slack, Discord, or ntfy channel. It asks only for the environment-variable name, never the secret value. `init --yes` sends nothing unless notification flags explicitly select channels. An existing config is never overwritten, and no repeat test is sent on refusal.

See [notification setup and the real-GPU ntfy checklist](docs/notifications.md). On RunPod, check workspace persistence and filesystem locking before choosing `IDLESTOP_HOME=/workspace/.idlestop`.

## Estimated costs and reports

```sh
idlestop start --price 2.50
idlestop report --week
idlestop report --all --json
idlestop report --all --price 3.00
```

`start --price` applies to that run only. The order is CLI price → configured whole-machine price → provider-specific published per-GPU estimate → an explicitly sourced default if present → unknown. CLI/config prices are **never multiplied by GPU count**. The bundled catalog currently has eight verified RunPod model/variant estimates, with sources and dates; unsupported providers/variants stay unknown. No runtime price fetches occur.

Reports preserve each idle period's price snapshot. `report --price` is a labeled **what-if** calculation and does not rewrite history. “Today” begins at the CLI host's local midnight; “week” is the trailing 168 hours; “all” means retained observed history.

Waste begins when the detector enters IDLE, after qualification. Would-have-saved begins after the recorded cancel window, assuming the future hook and stop succeed. Actual saved dollars are zero in Phase 2. Unknown totals remain unknown, with a separate priced subtotal and unpriced time. See [cost math and JSON fields](docs/costs.md).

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

`start --mock` uses real time and your selected home's config, including explicitly configured notifications. **`demo` always stays offline.** Pause/resume requests are acknowledged at the next sample, normally within ten seconds, up to sixty during telemetry-error backoff. Pauses persist; restart reapplies grace.

SQLite WAL stores minute machine/per-GPU summaries, cost snapshots, controls, and notification attempts with daily database retention. A crash-abandoned period ends at its last observed heartbeat, so downtime does not become waste. JSONL events have readable reasons and IDs; the append-only file needs operational rotation for long deployments. Full command lines, credentials, and endpoint values are not stored in samples/events. Container process names/users can be unavailable; full physical-host GPU visibility remains unverified and must be established before future enforcement.

**No telemetry.** With no notification channels configured, runtime makes no HTTP calls. Configured notification endpoints are the only Phase 2 network destinations. Provider/metadata requests and hooks are not implemented. `doctor` stays offline unless `--test-notification` is explicitly requested.

## Development and evidence

Python 3.9–3.12 are tested. Linux is the production target; Mac development uses mock telemetry. NVML is primary; SMI fallback is selected only if NVML initialization fails. Mid-run errors retry conservatively. Unsupported MIG utilization remains unknown.

```sh
python -m pip install -e '.[dev]'
ruff check src tests scripts
ruff format --check src tests scripts
mypy --strict src/
pytest --cov=idlestop --cov-report=term-missing
```

CI checks Python 3.9–3.12, individual detector/policy/cost coverage gates, packaging, and non-root containers with runtime networking/capabilities disabled. Notification tests mock HTTP; no real GPU/provider/phone result is claimed from them.

- [Phase 2 report](docs/reports/phase-2.md)
- [Notification setup and live ntfy checklist](docs/notifications.md)
- [Costs and report JSON](docs/costs.md)
- [Phase 1 report](docs/reports/phase-1.md) and [GPU checklist](docs/manual-gpu-check.md)
- [Decision log](DECISIONS.md), [approved plan](docs/phase-0-plan.md), [original specification](docs/build-spec.md)

[MIT License](LICENSE).
