# idlestop — Build Specification for the Coding Agent

> Read this entire document before doing anything. It is the single source of truth for this project.
> Work in phases. **Stop at the end of every phase** and wait for my confirmation before continuing.

---

## 0. How we work together

- I (Mithun) make the product and design decisions; you implement them. When a decision is not specified here, **propose 2–3 options with trade-offs and wait for me to pick**. Don't silently choose.
- Every significant decision goes into `DECISIONS.md` (format in §14). I will use this file to explain the project in interviews, so write it in plain English a non-expert can follow.
- Small, reviewable commits with clear messages. One logical change per commit.
- End every phase with a **Phase Report**:
  1. What was built (bullet list)
  2. Files added or changed
  3. How to try it (exact commands)
  4. Test results (paste the pytest summary)
  5. Decisions made (link to the DECISIONS.md entries)
  6. Known limitations / open questions for me
- **Never invent facts about third-party APIs** (RunPod, AWS, GCP, Vast.ai, Lambda, NVML). Check the official docs, link the exact docs URL in a code comment and in DECISIONS.md, and tell me if something is uncertain.
- Never put secrets in code, tests, logs or example files.

---

## 1. Product summary

**Name:** idlestop
**One-line pitch:** "idlestop watches your rented GPU. If it's sitting idle, it warns you and shuts the machine down before it wastes your money."

**The problem (from research):**
- People renting GPUs by the hour regularly pay for machines left idle: forgotten overnight, a finished training run, an open Jupyter tab. Documented cases include ~$840 on Hugging Face Spaces, an H100 left running for 11 days on GCP Vertex AI, and hundreds of dollars on Paperspace.
- RunPod and Vast.ai have **no stop-when-idle feature**. RunPod's documented approach is a fixed sleep timer (`sleep 2h; runpodctl stop pod ...`).
- Where idle shutdown exists (SageMaker, Vertex Workbench, Paperspace, Colab Enterprise), it checks **the wrong signal**: kernel, notebook connection or SSH activity. An open browser tab keeps the machine billing even when the GPU does nothing.

**idlestop's core idea:** decide "idle" from **what the GPU is actually doing**, warn the user, run their safety hook (e.g. save a checkpoint), then stop the machine.

**Target users:** individuals and small teams renting GPUs by the hour: fine-tuners, Stable Diffusion and local-LLM users on RunPod/Vast, grad students on cloud credits, startups on AWS/GCP.

**Lessons from similar launches (must follow):**
- Lead with a **dollar amount** everywhere.
- **One-line install** (`pip install idlestop`). No sudo, no `curl | bash`.
- **No telemetry.** Ever.
- **RunPod support on day one**, not just AWS.

---

## 2. Non-goals (do NOT build these)

- A general GPU monitoring dashboard (nvtop/nvitop already do this well).
- A web UI or SaaS backend.
- Kubernetes operators or cluster schedulers.
- Support for AMD/Intel GPUs in v1 (design the backend interface so it can be added later).
- Windows support in v1 (Linux only; macOS only for development via the mock backend).
- Any ML-based "smart" detection. All logic must be explainable rules.

---

## 3. Tech stack and constraints

| Area | Choice |
|---|---|
| Language | Python 3.9+ (test on 3.9, 3.10, 3.11, 3.12) |
| Packaging | `pyproject.toml`, hatchling build backend, `src/` layout |
| GPU data | `nvidia-ml-py` (official NVML bindings, imported as `pynvml`). Fallback: parse `nvidia-smi --query-gpu=... --format=csv` only if NVML init fails |
| CLI | `typer` |
| Terminal output | `rich` |
| Config | YAML (`pyyaml`), validated with `pydantic` v2 |
| Storage | stdlib `sqlite3` |
| HTTP (notifications, provider APIs) | `httpx` |
| Optional extras | `idlestop[aws]` → `boto3`; `idlestop[gcp]` → `google-cloud-compute` (only if the plain REST API isn't simpler; propose) |
| Dev tooling | `ruff` (lint + format), `mypy --strict` on `src/`, `pytest`, `pytest-cov` |
| CI | GitHub Actions: lint, type-check, tests on 3.9–3.12, coverage report |

**Hard environment constraints:**
1. **Must run inside Docker containers without systemd and without root.** RunPod and Vast pods are containers. The daemon is a normal background process with a pidfile. systemd unit installation is an optional extra for full VMs.
2. **Must run on a Mac with no GPU** for development, using the mock backend (§6).
3. **Resource budget:** the daemon must use **< 1% of one CPU core on average and < 60 MB RSS**. Measure and report this in Phase 1.
4. **Zero network calls** except notifications and provider APIs the user has explicitly configured.

---

## 4. Repository layout

```
idlestop/
├── pyproject.toml
├── README.md
├── DECISIONS.md
├── CHANGELOG.md
├── CONTRIBUTING.md
├── LICENSE                      # MIT (confirm with me in Phase 0)
├── .github/
│   ├── workflows/ci.yml
│   ├── workflows/release.yml    # PyPI trusted publishing (Phase 6)
│   └── ISSUE_TEMPLATE/
├── docs/
│   ├── providers.md
│   ├── safety.md
│   └── demo.tape                # vhs script for the README GIF
├── src/idlestop/
│   ├── __init__.py
│   ├── cli.py                   # typer app, all commands
│   ├── config.py                # pydantic models, load/save, defaults
│   ├── clock.py                 # Clock interface + RealClock + FakeClock (for tests)
│   ├── gpu/
│   │   ├── base.py              # GpuBackend protocol + data classes
│   │   ├── nvml.py              # real backend
│   │   ├── smi.py               # nvidia-smi fallback
│   │   └── mock.py              # scenario replay backend
│   ├── host.py                  # CPU, network throughput, process list (psutil-free if possible; propose)
│   ├── detector.py              # sample → idle/active classification
│   ├── policy.py                # state machine (§8)
│   ├── cost.py                  # price table lookup, waste math
│   ├── storage.py               # SQLite schema + queries
│   ├── notify/
│   │   ├── base.py
│   │   ├── slack.py
│   │   ├── discord.py
│   │   └── ntfy.py
│   ├── providers/
│   │   ├── base.py              # Provider protocol: detect(), stop(), describe()
│   │   ├── runpod.py
│   │   ├── aws.py
│   │   ├── gcp.py
│   │   ├── vast.py              # Phase 3b, verify docs first
│   │   └── generic.py           # user-supplied command
│   ├── diagnose.py              # Phase 4 heuristics
│   ├── exporter.py              # Phase 5 Prometheus endpoint
│   ├── daemon.py                # main loop, pidfile, signal handling
│   └── data/
│       ├── prices.yaml
│       └── scenarios/*.yaml     # mock scenarios
└── tests/
    ├── unit/
    ├── scenarios/
    └── integration/
```

Adjust if you have a strong reason, but explain the change in DECISIONS.md.

---

## 5. Data model

```python
@dataclass(frozen=True)
class GpuSample:
    ts: float                 # unix seconds
    index: int                # GPU index
    uuid: str
    name: str                 # e.g. "NVIDIA A100-SXM4-80GB"
    util_gpu: int             # 0-100, NVML utilization.gpu
    util_mem: int             # 0-100, NVML utilization.memory (memory controller activity)
    mem_used_mb: int
    mem_total_mb: int
    power_w: float | None
    processes: list[GpuProcess]

@dataclass(frozen=True)
class GpuProcess:
    pid: int
    name: str | None          # may be None inside containers (PID namespace mismatch)
    user: str | None
    mem_used_mb: int | None

@dataclass(frozen=True)
class HostSample:
    ts: float
    net_rx_bytes_per_s: float
    net_tx_bytes_per_s: float
    cpu_percent: float
    process_cmdlines: list[str]   # for allowlist matching
```

**Container caveat (must handle):** inside containers, NVML often reports host PIDs that don't exist in the container's PID namespace. Process names and users may be unavailable. Never crash on this; degrade gracefully and note it in `idlestop doctor` output.

---

## 6. Mock backend and scenarios

Scenarios are YAML files describing a GPU's behaviour over time. The mock backend replays them using `FakeClock`, so a 6-hour scenario runs in milliseconds in tests and in ~30 seconds in `idlestop demo`.

Example format (propose improvements):

```yaml
name: training_then_forgotten
description: "Training runs for 2h, finishes, then the pod is forgotten overnight."
gpus: 1
gpu_name: "NVIDIA A100-SXM4-80GB"
segments:
  - duration: 2h
    util_gpu: {mean: 92, jitter: 6}
    util_mem: {mean: 60, jitter: 10}
    mem_used_mb: 71000
    processes: [{pid: 1234, name: "python train.py"}]
    net_rx_mbps: 0.5
  - duration: 8h
    util_gpu: {mean: 0, jitter: 0}
    util_mem: {mean: 0, jitter: 0}
    mem_used_mb: 0
    processes: []
    net_rx_mbps: 0.01
expect:
  stop_after_minutes_from_idle_start: [30, 45]   # policy must act within this range (default config)
```

**Required scenarios (each must have a test asserting the expected outcome):**

| Scenario | Expected behaviour |
|---|---|
| `active_training` – 6h of steady 85–98% util | Never warn, never stop |
| `training_then_forgotten` – above | Warn ~30 min after idle begins, stop after cancel window |
| `epoch_gaps` – training with 2–4 min near-0% gaps every 20 min (evaluation/checkpoint) | Never warn |
| `model_download` – 25 min at 0% GPU util but 50–200 MB/s network rx, then training | Never warn (network keep-alive) |
| `forgotten_jupyter` – 0% util, a process holding 20 GB memory for 5h | Warn + stop; diagnosis says "process holding memory while idle" |
| `spiky_dataloader_bound` – util alternating 0% / 70% every few seconds, avg ~25% | Never stop (it's working, just inefficiently); Phase 4 diagnosis flags data-loading bottleneck |
| `boot_grace` – machine starts idle for 15 min, then training | Never warn (startup grace period) |
| `multi_gpu_partial` – GPU0 busy, GPU1 idle for hours | Never stop the machine (machine-level decision requires ALL GPUs idle); report shows GPU1 idle cost |
| `allowlisted_process` – 0% util but a process matching `allowlist` is running | Never stop |
| `paused` – idle while user ran `idlestop pause 2h` | No action until pause expires, then normal behaviour |

---

## 7. Idle detection (the core algorithm)

Implement exactly this, with every threshold configurable. Document it in DECISIONS.md and README.

**Sampling:** every `sample_interval` (default **10s**), collect one `GpuSample` per GPU and one `HostSample`.

**Per-sample classification (per GPU):** a GPU sample is **idle** if
`util_gpu <= gpu_util_threshold` (default **5**) AND `util_mem <= mem_util_threshold` (default **5**).

**Machine-level sample:** the machine is **idle at time t** if ALL GPUs are idle at t.

**Keep-alive signals** (any one makes the machine count as active at t):
1. Network throughput (rx + tx), averaged over the last 60s, ≥ `network_keepalive_mbps` (default **5 MB/s**). Purpose: model and dataset downloads.
2. A running process whose command line matches any regex in `keepalive_processes` (default empty list).
3. An active pause (`idlestop pause`).
4. Within `startup_grace` (default **20 min**) after the daemon starts.

**Idle window with gap tolerance:**
- The machine becomes **IDLE** when it has been idle for `idle_window` (default **30 min**) **and** at least `idle_fraction` (default **0.95**) of samples in that window were idle **and** there was no continuous active stretch longer than `max_active_burst` (default **60s**) in the window.
- This prevents brief spikes (someone running `nvidia-smi`, a quick test) from resetting the clock forever, while any real work resets it.
- Any continuous active stretch > `max_active_burst` resets the machine to ACTIVE.

Write unit tests for the edges: exactly at thresholds, a single active sample, a 61-second burst, empty process lists, NVML errors mid-run.

---

## 8. Policy state machine

```
ACTIVE ──(idle window met)──▶ IDLE ──(dry run)──▶ log "would stop" + optional notify ──▶ (stays IDLE until activity)
                               │
                               └─(enforce)──▶ WARNING ──(cancel window elapsed, still idle)──▶ PRE_STOP_HOOK ──(hook ok)──▶ STOPPING ──▶ STOPPED
                                                 │                                              │
                                     (activity / cancel / pause)                     (hook failed & on_hook_failure=abort)
                                                 ▼                                              ▼
                                               ACTIVE                                      ACTIVE + notify error
```

Rules:
- **WARNING:** send a warning notification immediately. Wait `cancel_window` (default **10 min**). If any activity, `idlestop cancel`, or `idlestop pause` happens, return to ACTIVE and send "Stop cancelled".
- **PRE_STOP_HOOK:** if `pre_stop_hook` is configured, run it as a subprocess with timeout `pre_stop_hook_timeout` (default **5 min**). Capture stdout/stderr to the log. If it fails or times out and `on_hook_failure: abort` (default), do NOT stop; notify the user.
- **STOPPING:** call `provider.stop()`. Notify "Stopping now. Estimated $X saved vs. running until morning" (see §9 for the math). Record everything to SQLite.
- If `provider.stop()` fails, retry with exponential backoff (3 attempts), then notify with the error and stay in a `STOP_FAILED` state (keep monitoring).
- Every state transition is logged as one JSON line in `~/.idlestop/events.jsonl` with: timestamp, from-state, to-state, reason (human-readable), the key numbers (idle minutes, util averages, network rate).

---

## 9. Cost model

- `data/prices.yaml`: hourly on-demand prices for common GPUs per provider, e.g.:

```yaml
# Approximate on-demand USD/hour per GPU. Source + date required for every entry.
- match: "A100.*80GB"
  default: 1.89
  runpod: 1.89
  aws: 4.10
  source: "<docs URL>"
  as_of: "2026-12"
```

  Fill this from the providers' public pricing pages with sources and dates. If you can't verify a price, leave it out rather than guessing.
- Price resolution order: `--price` CLI flag → `price_per_hour` in config → price table (provider-specific, then default) → unknown (report hours only, no dollars, and tell the user how to set a price).
- `price_per_hour` means **the whole machine's** hourly price. If from the table, multiply the per-GPU price by GPU count.
- **Wasted $** = idle hours (machine-level IDLE + WARNING time) × price per hour.
- **Saved $ (enforce mode)** = hours between stop time and the next time the user starts the machine, capped at `savings_cap_hours` (default **12h**) to stay conservative, × price. If we can't know when it restarted, use the cap. Label it "estimated."
- **Would-have-saved $ (dry run)** = idle time beyond the point where enforce mode would have stopped, × price.
- All dollar figures are labelled "estimated" in UI and docs.

---

## 10. Configuration

Location: `$IDLESTOP_HOME/config.yaml`, where `IDLESTOP_HOME` defaults to `~/.idlestop`. **On RunPod, recommend `/workspace/.idlestop`** so state survives pod restarts (detect RunPod and suggest it in `idlestop init`).

```yaml
enforce: false                  # DRY RUN by default
provider: auto                  # auto | runpod | aws | gcp | vast | generic | none
price_per_hour: null            # USD for the whole machine; null = use price table

detection:
  sample_interval: 10s
  gpu_util_threshold: 5
  mem_util_threshold: 5
  idle_window: 30m
  idle_fraction: 0.95
  max_active_burst: 60s
  network_keepalive_mbps: 5
  startup_grace: 20m
  keepalive_processes: []       # regexes, e.g. ["train\\.py", "accelerate launch"]

action:
  cancel_window: 10m
  pre_stop_hook: null           # e.g. "python save_checkpoint.py"
  pre_stop_hook_timeout: 5m
  on_hook_failure: abort        # abort | continue
  mode: stop                    # stop | terminate  (terminate requires explicit confirmation flag)

notify:
  slack_webhook: null
  discord_webhook: null
  ntfy_topic: null              # https://ntfy.sh/<topic>
  notify_in_dry_run: true
  cooldown: 30m

providers:
  runpod: {api_key_env: RUNPOD_API_KEY}
  aws: {}                       # uses standard boto3 credential chain / instance role
  gcp: {}
  generic: {stop_command: null} # e.g. "sudo shutdown -h now"

storage:
  retention_days: 30
```

- Durations accept `10s`, `30m`, `2h`.
- Secrets are read from **environment variables**, never stored in the config file. The config only holds the env var *name*.
- `mode: terminate` must ALSO require `--i-understand-terminate-deletes-data` on `idlestop start`. Otherwise refuse to start with a clear error.
- Invalid config → clear error message pointing to the exact field.

---

## 11. CLI commands

| Command | Behaviour |
|---|---|
| `idlestop init` | Interactive wizard: detect provider and GPUs, ask for price (offer table value), notification setup (send a test message), pre-stop hook, write config. Defaults to dry run. |
| `idlestop start [--enforce] [--foreground]` | Start the daemon (background by default, with pidfile at `$IDLESTOP_HOME/idlestop.pid`). Refuse if already running. `--enforce` overrides config for this run. Print a clear banner: DRY RUN or ENFORCING. |
| `idlestop stop` | Stop the daemon (not the machine). |
| `idlestop status` | Current state, per-GPU util, idle minutes, time until warning/stop, mode, provider, price, today's estimated waste. Exit code 0 if running, 1 if not. |
| `idlestop pause <duration>` | Suppress all actions for the duration (e.g. `2h`). Works from any shell while the daemon runs (use a file or socket under `$IDLESTOP_HOME`; propose). |
| `idlestop resume` | Cancel a pause. |
| `idlestop cancel` | Cancel an in-progress WARNING countdown. |
| `idlestop report [--today\|--week\|--all] [--json]` | Idle hours, estimated $ wasted / saved / would-have-saved, biggest idle periods, and Phase 4 findings. |
| `idlestop logs [-n 50] [--follow]` | Pretty-print events.jsonl. |
| `idlestop demo [scenario]` | Replay a mock scenario in fast-forward with a live rich display. Default: `training_then_forgotten`. Must work on a Mac with no GPU. |
| `idlestop test-stop` | Run the full stop flow in **noop mode**: warning notification, pre-stop hook, provider detection and credential check, but call `provider.stop(dry=True)`. Prints a checklist of what would happen. |
| `idlestop doctor` | Diagnose the setup: NVML available, GPUs found, container PID caveat, provider detected, credentials present, notification test, config valid, daemon running. Green/red checklist. |
| `idlestop exporter [--port 9877]` | Phase 5 Prometheus endpoint. |
| `idlestop --version` | Version. |

All commands support `--home <path>` to override `IDLESTOP_HOME`.

---

## 12. Providers (Phase 3)

Provider protocol:

```python
class Provider(Protocol):
    name: str
    def detect(self) -> bool: ...                 # am I running on this provider? fast, no side effects
    def describe(self) -> str: ...                # "RunPod pod abc123 (A100 80GB)"
    def check_credentials(self) -> CheckResult: ...
    def stop(self, dry: bool = False) -> StopResult: ...
```

Implement in this order. For each one, **read the current official docs first and link them in code comments and DECISIONS.md**:

1. **RunPod (first priority).** Detect via RunPod's pod environment variables (I believe `RUNPOD_POD_ID` is set inside pods; verify). Stop via the official API/CLI using `RUNPOD_API_KEY`. Confirm the exact endpoint or command (`runpodctl stop pod <id>` or the GraphQL/REST API) from the docs. Note in the README that stopped pods still pay for disk storage.
2. **AWS EC2.** Detect via IMDSv2 (`PUT http://169.254.169.254/latest/api/token`, then the metadata calls, with short timeouts). Stop via `boto3` `ec2.stop_instances` using the instance role or credential chain. Document the alternative: OS shutdown when "instance-initiated shutdown behavior" is set to stop. Detect and warn about spot instances.
3. **GCP Compute Engine.** Detect via the metadata server (`http://metadata.google.internal/computeMetadata/v1/` with header `Metadata-Flavor: Google`). Stop via the Compute API `instances.stop` using the service account.
4. **Generic.** Run the user-configured `stop_command`. This covers Lambda Cloud, Paperspace and anything else. For Lambda, check the docs on whether instances can be stopped or only terminated, and document it.
5. **Vast.ai (3b, after the others work).** Verify detection env vars and the stop API/CLI in the docs before implementing.

`provider: auto` runs `detect()` on each provider in order with short timeouts (< 1s total when not on a cloud) and picks the first match; otherwise `none` (dry-run only, with a warning).

All provider network calls are mocked in tests. **Never call a real provider API in CI.**

---

## 13. Notifications

- Slack incoming webhook, Discord webhook, ntfy.sh topic (free phone push without an account).
- Message templates (keep them short, lead with dollars):
  - **Dry-run idle:** "💤 idlestop (dry run): GPU idle for 30 min on runpod pod abc123 (~$0.95 so far). Enforce mode would stop it now."
  - **Warning:** "⚠️ idlestop: GPU idle 30 min (~$0.95). Stopping runpod pod abc123 in 10 min. Run `idlestop pause 2h` to keep it running."
  - **Cancelled:** "✅ idlestop: activity detected, stop cancelled."
  - **Stopped:** "🛑 idlestop: stopped runpod pod abc123. Est. ~$X saved vs. running until morning."
  - **Error:** "❗ idlestop: failed to stop pod abc123: <short error>. Still monitoring."
- Respect `cooldown`. Never send more than one dry-run idle notification per idle period.
- Notification failures never crash the daemon. Log them and continue.

---

## 14. DECISIONS.md format

```markdown
## D-007: Idle requires ALL GPUs idle, not any
**Date:** 2026-12-10  **Phase:** 1
**Context:** Multi-GPU machines often have one busy GPU and others idle.
**Options:** (a) stop if any GPU idle  (b) stop only if all idle  (c) per-GPU actions
**Decision:** (b)
**Why:** Stopping the machine kills work on the busy GPU; per-GPU actions aren't possible on rented machines.
**Trade-off:** Partially idle machines keep billing; we report that cost instead.
**Interview one-liner:** "We stop the whole machine, so we only act when every GPU is idle, and we surface partial waste in the report instead."
```

Required entries at minimum: idle definition, gap tolerance, network keep-alive, startup grace, all-GPUs rule, dry-run default, stop vs. terminate, cancel window, hook failure behaviour, pause mechanism, storage choice, cost math and caps, container PID handling, each provider's stop method.

---

## 15. Storage

SQLite at `$IDLESTOP_HOME/idlestop.db`:
- `samples` — downsampled machine-level samples (store a 1-minute aggregate, not every 10s sample): ts, gpu count, avg/max util, mem used, net rate, state.
- `idle_periods` — start, end, duration, estimated $, outcome (resumed / stopped / dry-run).
- `events` — mirror of state transitions.
- Retention cleanup daily (`retention_days`).
- Use WAL mode. Schema version table with simple migrations.

---

## 16. Daemon

- Main loop driven by the `Clock` interface (RealClock in production, FakeClock in tests/demo).
- Handle SIGTERM/SIGINT gracefully (flush DB, remove pidfile).
- If NVML errors mid-run, log, back off, retry. Never treat "no data" as "idle" (fail safe: unknown = active).
- If the daemon restarts, the startup grace applies again (log it).
- Measure CPU and memory over a 30-minute mock run and record the numbers in the Phase 1 report.

---

## 17. Testing requirements

- Unit tests for detector edges (§7), the state machine (every transition), the cost math, config validation, and duration parsing.
- Scenario tests for every scenario in §6, run with FakeClock, asserting exact outcomes.
- Provider tests with HTTP and boto3 mocked (`respx` for httpx, `botocore.stub.Stubber` for boto3).
- Notification tests with HTTP mocked.
- CLI tests via typer's `CliRunner`.
- Coverage target: ≥ 85% on `detector.py`, `policy.py`, `cost.py`; ≥ 75% overall.
- I will manually test on a real GPU (Kaggle notebook or a RunPod pod). Give me a short manual test checklist at the end of Phases 1 and 3.

---

## 18. Phases and definition of done

### Phase 0 — Plan (no code)
- Confirm or propose changes to: repo layout, module boundaries, data model, config schema, pause mechanism (file vs. socket), license, and any unclear spec points.
- List the questions you need me to answer.
- **Done when:** I approve the plan.

### Phase 1 — Detection + dry run (the validation MVP)
- gpu backends (nvml, smi fallback, mock), host sampling, detector, policy (dry-run paths only), storage, daemon, CLI: `start/stop/status/pause/resume/logs/demo/doctor` (basic), config + `init` (basic).
- All §6 scenarios pass.
- Resource usage measured.
- **Done when:** `pip install -e .` works; `idlestop demo` shows a forgotten pod being detected in under a minute on my Mac; all tests pass; Phase Report delivered.

### Phase 2 — Cost, reports, notifications
- prices.yaml with sources, cost math, `report` (+ `--json`), Slack/Discord/ntfy, cooldowns, init wizard sends a test notification.
- **Done when:** a dry run on a real GPU sends me an ntfy push with a dollar estimate, and `idlestop report` shows correct numbers for mock scenarios (tests assert exact values).

### Phase 3 — Enforce mode + providers
- WARNING → hook → STOPPING flow, cancel/pause, retries, RunPod → AWS → GCP → Generic (→ Vast in 3b), `test-stop`, full `doctor`.
- Terminate mode behind the explicit flag.
- **Done when:** on a real RunPod pod, `idlestop test-stop` passes, and a real enforce run stops the pod after the cancel window with all notifications. Give me the exact steps to test this safely.

### Phase 4 — Light diagnosis
- Heuristics with plain-English finding + suggested fix:
  - Idle GPU with a process holding memory → "forgotten process or notebook kernel still running (pid, command if known)".
  - GPU util low/spiky while the owning process uses high CPU → "likely data-loading bottleneck: try more DataLoader `num_workers`, `pin_memory=True`, prefetching".
  - Util repeatedly dropping to ~0 between short bursts → "frequent sync points or small batches: try a larger batch size".
  - Partially idle multi-GPU machine → "GPU N idle X% of the time (~$Y): consider a smaller instance".
- Shown in `report`. Each heuristic unit-tested against scenarios.
- **Done when:** the `spiky_dataloader_bound` and `forgotten_jupyter` scenarios produce the correct findings.

### Phase 5 — Exporter + attribution
- `idlestop exporter` serving Prometheus text format: `idlestop_gpu_utilization{gpu}`, `idlestop_machine_state{state}`, `idlestop_idle_seconds_total`, `idlestop_estimated_waste_dollars_total`, `idlestop_stops_total`. Document names as a stable API.
- Per-Linux-user attribution of idle-holding processes on shared servers (report only).
- **Done when:** Prometheus can scrape it (include a sample `prometheus.yml`).

### Phase 6 — Release
- README for strangers (structure below), CONTRIBUTING, CHANGELOG, issue templates, 3–5 real "good first issue" tickets (e.g. new provider adapters), demo GIF via `docs/demo.tape`, RunPod startup-command snippet, PyPI trusted-publishing workflow, version `0.1.0`.
- README structure:
  1. Pitch + one dollar example in the first 3 lines
  2. Demo GIF
  3. Quickstart (RunPod, AWS, any Linux GPU box), each ≤ 5 commands
  4. How idle is detected (short, plain English)
  5. Safety model (dry run default, warnings, cancel, hooks, stop vs. terminate)
  6. Config reference
  7. FAQ: "How is this different from nvitop?", "...from provider auto-shutdown?", "Will it kill my training?", "Does it phone home?" (no)
  8. Contributing
- **Done when:** `pip install idlestop` from TestPyPI works in a fresh container, and the README quickstart works verbatim.

---

## 19. Safety rules (non-negotiable)

1. **Dry run is the default.** Nothing is ever stopped unless the user explicitly enables enforce mode.
2. **Always warn first,** with a cancel window, before stopping.
3. **Unknown = active.** If data is missing or NVML errors, never treat it as idle.
4. **Pre-stop hook failure aborts the stop** by default.
5. **Stop, not terminate,** by default. Terminate needs config + an explicit CLI flag.
6. **Never stop the machine while any GPU is active** or a keep-alive signal is present.
7. **Every action is logged with a human-readable reason.**
8. **No telemetry.** No network calls except those the user configured.

If any implementation choice could weaken one of these rules, stop and ask me.

---

**Start with Phase 0 only. Do not write code until I approve the plan.**