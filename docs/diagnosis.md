# Light diagnosis — Phase 4

Diagnosis adds plain-English findings and suggested fixes to `idlestop report` and the offline demo. These are explainable hypotheses from sampled evidence. They never change idle eligibility, warning windows, hooks, provider actions or machine cost totals. Phase 5 adds a separate [exporter](exporter.md) and opt-in [UID attribution](attribution.md); neither changes these rules.

Try all three positive examples without a GPU, network access, credentials or a state directory:

```sh
idlestop demo forgotten_jupyter --seconds 0 --price 2
idlestop demo spiky_dataloader_bound --seconds 0 --price 2
idlestop demo multi_gpu_partial --seconds 0 --price 2
```

The default forgotten-training demo still reports **$15.00 estimated waste / $14.67 estimated would-have-saved** at the synthetic $2/hour. The notebook example reports a process holding memory while idle. The spiky example reports a likely data-loading bottleneck and DataLoader tuning ideas. The partial-GPU example shows a separate equal-share allocation and suggests checking whether a smaller instance fits the workload.

For a running monitor, wait for at least one complete diagnosis window, then use:

```sh
idlestop report --today
idlestop report --week --json
idlestop report --all --price 3
```

Reports use stored evidence only. They do not read live process arguments, query GPU drivers, check cloud credentials, run hooks or send notifications. An empty report creates no state directory. A short run or older database can have no findings because it lacks sufficient evidence; that is not proof of an efficient workload.

## Rules and evidence

Defaults are configurable in `diagnosis`; see the [full configuration](configuration.md).

| Finding | Required default evidence in a complete five-minute window | Suggested investigation |
| --- | --- | --- |
| `memory_holding` | ≥80% valid coverage; GPU idle ≥90% of observed time; the same reported process holds ≥256 MiB while idle for ≥90% of observed time | Check/save work, then close unused notebook kernels or end a forgotten process yourself |
| `data_loading` | ≥80% valid coverage; mean GPU utilization ≤40%; ≥3 completed short idle/busy cycles; one GPU owner uses ≥80% of one CPU core for ≥150 seconds | Profile input loading; tune DataLoader `num_workers`, `pin_memory=True`, and prefetching |
| `short_bursts` | ≥80% valid coverage; ≥3 idle-bracketed busy bursts, each ≤60 seconds; no qualifying data-loading finding | Profile synchronization/transfers; try a larger batch if memory permits |
| `partial_gpu` | ≥80% valid coverage; GPU idle ≥80% of observed time; idle alongside a busy visible peer ≥20% of observed time | Check whether a smaller instance fits the actual workload |

“Idle” uses **both** configured GPU and memory-controller activity thresholds, not allocated memory. Counts/fractions are time-weighted, so one-second enforcement polling cannot outweigh ten-second monitoring simply by generating more samples. CPU is percent of **one core** and may exceed 100% for a multithreaded process. High host CPU alone never establishes owner CPU. Data-loading advice takes precedence over generic short-burst advice on that GPU/window.

The accumulator stores bounded statistics rather than all raw samples: at most 64 GPUs and 128 process identities per GPU/window. Owner truncation suppresses process-specific findings. It records only intervals between consecutive valid GPU readings, using the later instantaneous reading for that observed interval. A gap longer than 1.5 times configured cadence is unobserved, not forward-filled. Unknown readings and window boundaries break burst sequences. Wall-clock jumps, GPU UUID/index changes, price changes and allocation-inventory verification changes reset pending evidence. Shutdown discards an unfinished window.

Diagnosis can observe inefficiency during startup grace, a pause or a keep-alive. Those still protect enforcement. It never supplies a signal to the detector or policy. Ten-second sampling can alias faster bursts; the mock suite checks ten sampling offsets plus one-second replay, not every possible real waveform.

## CPU ownership and privacy

Linux CPU collection reads bounded `/proc/PID/stat`/`comm` records only for driver-reported GPU owners, with at most 128 distinct owners per collection. It subtracts user+system ticks over monotonic elapsed time and checks process start time before/after the name read. Exited, reused, denied, malformed or reset counters are unknown. It does not sum live DataLoader children or use total machine CPU as a substitute.

NVML can report host PIDs inside an isolated container. A matching number in that container can belong to a different process. The collector therefore requires a positive host-proc indication: a genuine kernel `kthreadd` at PID 2, confirmed by `Name`, `Pid` and `Kthread` status fields. This is a conservative inference from the Linux boot sequence, not a general namespace API. Missing/denied/older-kernel fields withhold owner CPU evidence. The tool does not request extra privileges, host mounts or host PID sharing. Such containers can still produce driver-PID memory findings and GPU-only short-burst/partial-idle findings.

Historical evidence retains PID/start-time ticks, a fixed program category (`python`, `jupyter`, `training launcher`, or unknown), GPU identity and numeric statistics. **No argv, arbitrary program name or username is persisted for diagnosis.** Program labels are unavailable when PID alignment is unverified. Process findings are scoped to a monitor session, avoiding accidental merging across restarts. Full historical commands cannot be reconstructed. Phase 5 numeric UID attribution is a separate explicit opt-in; default diagnosis does not store UID aggregates.

## Partial-GPU dollars

The allocation is:

```text
observed GPU-idle time alongside a busy peer
    × recorded whole-machine hourly price / recorded GPU count
```

The divisor must be verified using a current successful enforcement check with matching assigned count, or an independently configured full-machine UUID declaration. A known conflict cannot be overridden. Mock/demo scenarios declare their synthetic complete inventory. **Diagnosis makes no extra cloud calls to obtain a count.** A normal dry run with only container-visible GPUs may therefore show time but withhold dollars. Do not copy a restricted visible list into the full-machine declaration without independent verification.

Recorded price/count/verification snapshots survive future config changes. A report `--price` is an explicit what-if and retains original quote provenance; it cannot bypass unverified inventory, even with a zero price. Unknown prices and unverified inventory have separate time fields and a verified priced subtotal. This is an equal-share comparison aid, including on heterogeneous machines, not a provider bill or guaranteed savings. It is **never added to machine waste or saved/potential totals**. Only time alongside a busy peer is allocated, avoiding all-idle machine waste overlap.

In the full six-hour two-GPU fixture at $2/hour, 71 completed windows cover 21,300 observed seconds. GPU1's separate allocation is **$5.92**, while qualified machine waste stays **$0.00**. The final unfinished window is excluded. Changing the instance may affect capacity/throughput; verify before acting.

## Historical reports and JSON

SQLite **schema 4** migrates older databases transactionally and adds `diagnosis_windows` with session, boundaries, redacted evidence, rule snapshots and price provenance. Existing aggregates/idle periods/actions remain intact. Daily retention deletes expired completed windows. There is no invented CPU/burst history or backfill from old minute averages. `diagnosis.enabled: false` stops new collection; retained findings remain reportable until retention removes them. Restart the monitor after editing config.

Report JSON **schema 2** gains additive fields:

| Field | Meaning |
| --- | --- |
| `diagnosis_schema_version` | `1`, version of the diagnosis portion |
| `diagnosis_window_count` | Retained completed windows overlapping the selected report range, including windows with no finding |
| `findings` | Grouped findings, suggested fixes, evidence, source windows and recorded rule/quote snapshots |
| `diagnosis_notes` | Scope, privacy, sampling and allocation qualifications |

Each finding includes `kind`, `gpu_uuid`, `gpu_index`, optional `process` (PID, start ticks, fixed category, monitor session), `finding`, `suggested_fix`, original `first_window_start`/`last_window_end`, `matched_windows`, `evidence`, `rule_snapshots`, `historical_price_quotes`, and `is_what_if`. Partial rows additionally expose `estimated_allocated_idle_dollars`, `priced_allocation_subtotal_dollars`, `unpriced_partial_idle_seconds`, `unverified_inventory_partial_idle_seconds`, `allocation_basis` and `allocation_snapshots` (recorded count/verification/applied rate/original quote). Dollars are rounded USD strings or null; unknown is distinct from zero.

Report boundaries **prorate** a completed window's aggregate time/dollars. JSON marks `evidence.range_clipping_approximate`; cycle counts become proportional estimates, and maximum memory remains the full-window maximum. The finding was qualified against its full original window, which may extend outside the selected date range. Grouped first/last bounds can include gaps; only summed observed evidence contributes statistics. These limitations are explicit rather than pretending to know exact event times within a stored window.

## Verified sources

Checked 2026-12-06; the suggestions are inferences from measured patterns, not diagnoses promised by these sources:

- [PyTorch tuning guide](https://docs.pytorch.org/tutorials/recipes/recipes/tuning_guide.html): worker loading, pinned memory, synchronization and memory/batch trade-offs.
- [DataLoader reference](https://docs.pytorch.org/docs/2.15/data.html#torch.utils.data.DataLoader): `num_workers`, `pin_memory`, `prefetch_factor` (worker prefetch requires `num_workers > 0`). Tune and benchmark; more workers/prefetch also consume resources. idlestop does not depend on PyTorch or edit training code.
- [Linux `/proc` fields](https://docs.kernel.org/filesystems/proc.html) and [kernel init sequence](https://raw.githubusercontent.com/torvalds/linux/v6.17/init/main.c): CPU ticks, process start time, status fields and the conservative host-proc inference.
- [NVML process memory/ID](https://docs.nvidia.com/deploy/nvml-api/latest/api/structnvmlProcessInfo__t.html), [NVIDIA host-PID limitation](https://github.com/NVIDIA/nvidia-docker/issues/1483), and [NVIDIA process/privacy guidance](https://docs.nvidia.com/health-validation/operating/integration).

Real driver/container behavior still needs user validation. The earlier [disposable RunPod stop checklist](manual-runpod-check.md) remains pending; Phase 4 automated findings do not establish a real stop or phone push. See the [Phase 4 report](reports/phase-4.md) for its historical automated results and resource limitations, and the [Phase 5 report](reports/phase-5.md) for the approved observability work. Phase 6 requires separate approval.
