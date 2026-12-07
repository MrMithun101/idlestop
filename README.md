# idlestop
Watch your rented GPU, estimate idle waste, and warn before an explicitly enabled stop.
At a hypothetical **$2/hour, eight forgotten GPU hours cost an estimated $16**.

![Offline demo: training finishes, idle time qualifies, estimated waste reaches $15.00](docs/demo.gif)

The demo uses synthetic telemetry and an explicit hypothetical price. It shows **$15.00 estimated qualified-idle waste** and **$14.67 estimated would-have-saved** because billing estimates begin after the idle window and cancellation rules. It never stops a machine or sends a notification.

**Supervised beta candidate: 0.1.2b1 on TestPyPI; production PyPI publication is pending.** Linux with NVIDIA GPUs is the production target. macOS runs offline demos without a GPU. Python 3.9–3.12 are tested. Live GPU, provider shutdown and phone delivery still need the [manual checks](docs/providers.md); automated tests use mocked cloud operations. GitHub is private; the bundled manual below makes the beta guides readable without repository access. Repository-only links and the GIF still need access.

Candidate **0.1.2b1** includes the Phase 11 recovery fixes, Vast.ai support, the operator examples and the safety/reliability repairs. Install this checkout using [CONTRIBUTING.md](CONTRIBUTING.md), or use the TestPyPI instructions below. Historical **0.1.0** does not include those additions. TestPyPI is a test index; the release's benchmark and simulated installation checks do not establish live GPU/provider acceptance.

## Install and try it

Use a virtual environment you own; no sudo or systemd is needed:

```sh
python3 -m venv .venv
. .venv/bin/activate
```

For **TestPyPI**, install runtime dependencies from PyPI, then idlestop alone from TestPyPI. This keeps dependency resolution on the intended index; do not use `--extra-index-url`.

<!-- install:testpypi -->
```sh
python -m pip install 'nvidia-ml-py>=12.535.133,<14' 'typer>=0.15,<0.20' 'click>=8.1,<8.2' 'rich>=13.9,<15' 'PyYAML>=6.0.2,<7' 'pydantic>=2.9,<2.12' 'httpx>=0.27,<0.29' 'anyio>=4,<4.13'
python -m pip install --index-url https://test.pypi.org/simple/ --no-deps --only-binary=:all: idlestop==0.1.2b1
```

<!-- quickstart:offline -->
```sh
idlestop --version
idlestop demo --price 2
```

The offline demo runs in about 30 seconds. Add `--seconds 0` to skip display delays. Once production publication is complete, the one-line install will be `python -m pip install idlestop`; that command is not the current TestPyPI installation path. For a checkout, use the [contributor setup](CONTRIBUTING.md). See [release verification](docs/releasing.md) for artifact hashes and isolated acceptance.

## Read the beta manual without GitHub access

The wheel includes a self-contained HTML manual. Locate it after installing:

```sh
python -c 'from importlib.resources import files; print(files("idlestop").joinpath("data/beta/index.html"))'
```

Copy that file from the GPU to your own computer and open it in a browser. To read before installation, download the exact wheel with `pip download --index-url https://test.pypi.org/simple/ --no-deps --only-binary=:all: idlestop==0.1.2b1`, extract it using `python -m zipfile -e idlestop-0.1.2b1-py3-none-any.whl idlestop-beta-guide`, and open `idlestop-beta-guide/idlestop/data/beta/index.html`. It has no scripts or remote assets. All core beta guides are included; optional GitHub source/issue links remain private.

Start with the [supervised dry-run guide](docs/beta-guide.md), [feedback form](docs/beta-feedback.md) and [pending evidence record](docs/beta-results.md). No independent tester is asked to enable shutdown. Contact your supervisor through the invitation channel if you cannot access private issues. Prepared instructions and passing automated checks do not establish live GPU, phone, storage or provider success.

## Quickstart

The following blocks assume the package is installed in your active environment, NVIDIA drivers/devices are exposed, and the selected home has no existing config. `init` prompts for your **whole-machine USD/hour price**, optional notification environment-variable name, and optional checkpoint hook. Leave notifications/hooks blank for a local-only dry run. Never paste a secret into configuration.

### RunPod

Use a persistent, writable workspace with working SQLite/file locks. Confirm your template's storage and inject `RUNPOD_API_KEY` through its secret environment configuration before provider checks. `RUNPOD_POD_ID` identifies the local pod; `init` detects it. Provider checks may contact RunPod but never stop anything.

<!-- quickstart:runpod -->
```sh
export IDLESTOP_HOME=/workspace/.idlestop
idlestop init
idlestop doctor
idlestop start
idlestop report --today
```

Keep checkpoints on verified persistent storage. A stopped pod can lose container-disk contents and still incur storage charges. To launch monitoring alongside your own application, see the [RunPod startup wrapper](docs/runpod-startup.md); it preserves your chosen application as the container's main process.

### AWS EC2

Run inside the target GPU VM with IMDSv2 reachable and an instance role or configured boto3 credential chain. Explicit `aws` selection permits metadata, authentication and EC2 checks. Review [permissions and storage behavior](docs/providers.md#aws-ec2) before enforcement.

<!-- quickstart:aws -->
```sh
python -m pip install 'boto3>=1.35,<1.40'
idlestop init --provider aws
idlestop doctor
idlestop start
idlestop status
```

### Any Linux NVIDIA GPU box

This setup only monitors. `provider: none` allows no cloud action or metadata discovery; configure [Generic](docs/providers.md#generic-commands-and-lambda) separately if you later want an operator-defined stop command.

<!-- quickstart:linux -->
```sh
idlestop init --provider none
idlestop doctor
idlestop start
idlestop status
idlestop report --today
```

Run `idlestop stop` to stop **monitoring**; it never stops the machine. `idlestop start --foreground` keeps the monitor attached. Config and SQLite state live in `$IDLESTOP_HOME`, default `~/.idlestop`. Every command supports `--home PATH`.

## How idle is detected

- Sample GPU compute and memory-controller utilization every **10 seconds**. Both must be **≤5%** on every assigned GPU. Allocated VRAM alone does not mean work is happening.
- Qualify a full **30-minute observed window**, at least **95% idle**, with no continuous observed active stretch longer than **60 seconds**.
- A **60-second network average ≥5 MB/s**, a configured process keep-alive regex, a pause, or the **20-minute startup grace** protects the machine. Grace and pause require a fresh window afterward.
- Missing telemetry, incomplete inventory and collection gaps block action. A busy peer GPU protects the whole machine. Any current activity cancels a pending stop.

An idle boot first qualifies after about 50 minutes with defaults. Ten-second samples can miss work between observations. Workload findings suggest possible memory holders, loading bottlenecks, short bursts and partly idle machines; they are hypotheses, not profiler results. [Detection, reports and operational details](docs/usage.md).

## Optional operator examples (development checkout)

- [User-level systemd service](docs/systemd.md): guarded dry-run foreground monitoring on Linux VMs.
- [Event log rotation](docs/log-rotation.md): user-operated rename/create and follower restart behavior.
- [Upgrades and recovery](docs/upgrading.md): verified snapshots, isolated upgrade checks and rollback into a new home.
- [PromQL rules](docs/promql.md): priced subtotal/full cost, monitoring health and counter epochs.

The new offline staggered workload alternates busy GPUs, keeping machine-wide waste at zero:

```sh
idlestop demo multi_gpu_staggered --seconds 0 --price 2
```

## Safety model

**Dry run is the default.** Enforcement requires your explicit choice and full assigned-GPU verification. It warns first, waits a **10-minute cancellation window**, runs your checkpoint hook, then rechecks current activity before the provider request. Hook failure aborts by default. Configured remote notifications are best-effort; failed delivery does not suspend the local countdown.

```sh
idlestop pause 2h
idlestop cancel
```

Read [safety](docs/safety.md) and the [disposable RunPod checklist](docs/manual-runpod-check.md) before `idlestop start --enforce`. `idlestop test-stop` makes no provider mutation but **runs your real hook**. Default mode is stop; termination also requires `action.mode: terminate` and `--i-understand-terminate-deletes-data`. Stopping can discard ephemeral data and retain billable storage/IPs. An accepted request does not prove shutdown or ended billing. Cancellation cannot recall an already dispatched request.

Implemented adapters cover RunPod, AWS EC2, GCP Compute Engine, Vast.ai Docker instances and operator-configured Generic commands; live acceptance is pending. RunPod is the supervised beta target. Vast uses the local `CONTAINER_ID` and a named environment credential; read [provider behavior](docs/providers.md#vastai) and the [disposable Vast checklist](docs/manual-vast-check.md). Vast acceptance is mocked so far. MIG utilization, AMD/Intel GPUs, Windows and Kubernetes orchestration are unsupported. Partial GPU visibility blocks enforcement unless it exactly matches independently verified assigned inventory.

## Configuration and reports

See the [complete configuration reference](docs/configuration.md), [notifications](docs/notifications.md), [providers](docs/providers.md) and [cost definitions / JSON schema](docs/costs.md). Secrets are read from named environment variables, never stored in YAML. An existing config is never overwritten by `init`.

```sh
idlestop report --today
idlestop report --week
idlestop report --all --json
```

Prices resolve from CLI → whole-machine config rate → sourced provider/GPU catalog → unknown. Reports preserve recorded historical rates; `report --price` is a labeled what-if. Waste counts observed qualified IDLE/WARNING time; dry-run savings begin after the cancel window; accepted-stop savings are forecasts capped at the recorded 12-hour default. All dollar amounts are **estimated**, not verified billing savings. Unknown cost stays unknown, with a separate priced subtotal.

The [Prometheus exporter](docs/exporter.md) serves a stable read-only metrics API at `127.0.0.1:9877/metrics` in a separate foreground process. Its memory adds to the monitor's footprint. [Numeric effective-UID attribution](docs/attribution.md) is opt-in, report-only, keeps an unknown-owner bucket, and makes no per-user dollar charges. No user labels appear in metrics.

## FAQ

**How is this different from nvitop?** nvitop helps inspect GPU activity interactively. idlestop applies a conservative idle policy, records estimated costs, sends configured warnings and can stop the rented pod/VM after explicit setup.

**How is this different from provider auto-shutdown?** Provider mechanisms vary. idlestop uses GPU utilization plus network/process keep-alives rather than a fixed runtime or notebook connection alone. It runs inside the rented machine; it cannot verify billing externally. Read the provider guide instead of assuming all providers have the same stop behavior.

**Will it kill my training?** Active observed GPU work and keep-alives block stopping; unknown data also blocks it. Sampling cannot guarantee detection of every short workload or eliminate activity arriving after the last check. Start in dry run, verify inventory, use keep-alive rules/pause for special workloads, and validate a checkpoint hook before enabling enforcement.

**Does it phone home?** No telemetry, ever. Local-only auto detection with no channels makes no HTTP calls. Explicit provider selection or opted-in metadata permits discovery/auth/API traffic; explicitly configured notifications send only to those channels. The offline demo makes no external calls.

**Does stopping end every charge?** No. Storage/IP costs can continue, ephemeral data can be lost, and accepted requests may fail asynchronously. Reported savings are estimates. Back up data and verify provider-specific semantics.

## Contributing

Read [CONTRIBUTING.md](CONTRIBUTING.md), pick a [good first issue](https://github.com/MrMithun101/idlestop/labels/good%20first%20issue), and use the bug/feature templates. Tests mock cloud actions; CI checks Python 3.9–3.12, strict types, coverage, rootless containers and a real isolated Prometheus scrape. No credentials or real provider calls belong in CI.

[Changelog](CHANGELOG.md) · [MIT license](LICENSE) · [Release procedure](docs/releasing.md) · [Decision log](DECISIONS.md)
