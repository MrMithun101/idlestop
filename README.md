# idlestop

At a hypothetical $2/hour, eight forgotten GPU hours cost an estimated $16.
idlestop watches your rented GPU and detects idle time before it wastes more money.

**Phase 1: detection and dry run.** This version cannot stop a machine. Cost reports and notifications arrive in Phase 2; provider actions arrive in Phase 3. This development version has not been published to PyPI.

Try the demo on Mac or Linux, without a GPU, from this checkout:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
idlestop demo
```

The live display replays ten simulated hours in about 30 real seconds: two hours of training, then a forgotten GPU. After about 30 idle minutes the policy enters IDLE. Demos never invoke providers, hooks, or notifications. Use `idlestop demo --seconds 0` for an immediate replay.

On a Linux NVIDIA machine or inside a container, after installing:

```sh
idlestop init
idlestop doctor
idlestop start
idlestop status
idlestop logs
```

No root or systemd is needed. `start` backgrounds the daemon; `start --foreground` keeps it attached. `idlestop stop` stops monitoring and leaves the machine running. On RunPod, set `IDLESTOP_HOME=/workspace/.idlestop` before `init`, after checking the pod's workspace storage configuration.

For a background-process trial on a Mac without a GPU:

```sh
idlestop start --mock training_then_forgotten
idlestop pause 2h
idlestop resume
idlestop status --json
idlestop stop
```

`start --mock` uses real time; `demo` fast-forwards. Background mode uses your config's process patterns; the demo uses the scenario's patterns.

## How idle is detected

- Sample compute and memory-controller utilization every 10 seconds. Both must be at or below 5%. Allocated VRAM alone does not keep a GPU active.
- Every visible GPU must be idle. A busy GPU protects a partly idle machine.
- A 60-second RX+TX average of at least 5 MB/s, a configured process regex, a pause, or the 20-minute startup grace protects the machine.
- Qualify over a full 30-minute observed window: at least 95% idle samples and no continuous observed active stretch longer than 60 seconds. Current activity always blocks an idle transition.
- Missing data, incomplete inventory, unreadable required process lists, network warm-up, and sampling gaps block qualification. Unknown never means idle.

Grace and pauses discard actionable history. An idle boot therefore first qualifies after about 50 minutes with defaults. Activity after IDLE starts a fresh window. Ten-second sampling cannot guarantee observing work entirely between samples; the spiky scenario is tested at multiple offsets and one-second cadence.

The policy records one ACTIVE → IDLE event per idle episode and describes what enforcement would do. `--enforce`, configured enforcement, and terminate requests fail clearly in Phase 1.

## Configuration and state

Configuration lives in `$IDLESTOP_HOME/config.yaml`, default `~/.idlestop`. Every command accepts `--home`: command-level > global > environment > default.

```sh
idlestop --home /tmp/idlestop-demo init --yes
idlestop start --home /tmp/idlestop-demo --mock active_training
idlestop status --home /tmp/idlestop-demo
idlestop stop --home /tmp/idlestop-demo
```

See the [configuration reference](docs/configuration.md). SQLite pause/resume requests are applied at the next sample: normally within ten seconds, up to sixty during collection-error backoff. Pauses persist across restarts; startup grace always reapplies.

SQLite stores minute machine/per-GPU summaries with daily retention cleanup and a schema version. JSONL audit events carry event IDs and readable reasons. Full command lines and environment dumps are not persisted by the daemon. Container process names/users can be unavailable; `doctor` explains this. Full physical-host GPU coverage remains unverified and must be established before future enforcement.

**No telemetry.** Phase 1 makes no HTTP calls. Provider/metadata requests, hooks, and notification adapters are deferred. Notification config names environment variables rather than containing secrets.

## Development and evidence

Python 3.9–3.12 are tested. Linux is the production target; Mac development uses mock telemetry. NVML is primary; the read-only SMI fallback is selected only when NVML initialization fails. Mid-run errors retry with bounded backoff. Unsupported MIG utilization remains unknown.

```sh
python -m pip install -e '.[dev]'
ruff check src tests scripts
ruff format --check src tests scripts
mypy --strict src/
pytest --cov=idlestop --cov-report=term-missing
```

CI also tests as non-root in a network-disabled container without systemd or Linux capabilities.

- [Phase 1 report and resource measurements](docs/reports/phase-1.md)
- [Real-GPU manual checklist](docs/manual-gpu-check.md)
- [Decision log](DECISIONS.md)
- [Approved plan](docs/phase-0-plan.md) and [original specification](docs/build-spec.md)

[MIT License](LICENSE).
