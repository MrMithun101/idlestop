# Idle-holder attribution — Phase 5

Attribution is **opt-in** and report-only. It shares observed GPU-idle holder time among numeric effective Linux UIDs. It never charges a user, resolves a username, supplies enforcement eligibility, changes prices or adds user/process labels to Prometheus.

In your reviewed config, enable:

```yaml
attribution:
  enabled: true
```

Restart monitoring after changing config. This works independently of `diagnosis.enabled`; a thirty-minute idle qualification is not required. Startup grace, pause and keep-alives continue to protect enforcement but do not erase observation-only evidence.

```sh
idlestop report --today
idlestop report --week --json
idlestop report --all
```

These read stored aggregates only. Reports show UID/unknown shares, GPU-hours, process-memory time and the largest reported process allocation. `report --price` changes cost estimates separately and does not turn these shares into dollar charges.

## What is shared

A GPU observation must be below **both** configured GPU/memory-controller activity thresholds. A qualifying holder has at least `diagnosis.holding_memory_mb` (256 MiB by default) of measured GPU memory. That existing threshold is shared with memory-holding diagnosis, even if diagnosis itself is disabled. Allocation alone does not affect stop safety.

For an observed GPU interval, divide one GPU-second equally among qualifying processes, then group those shares by UID. Example: two holders from UID 1000 and one from UID 2000 over sixty observed seconds contribute **40 GPU-seconds** and **20 GPU-seconds** respectively. Memory size does not weight the time split. Two idle GPUs can contribute 120 GPU-seconds during sixty wall seconds.

Process-memory evidence is measured separately: sum each reported process's MiB × observed seconds. Reports show MiB-hours and a largest single-process allocation. This is not divided by the time-share denominator and is not money. Unmeasured memory remains unknown, with a known subtotal; it is never silently zero.

## Verify identity and preserve uncertainty

Linux `/proc/PID/status` lists real/effective/saved/filesystem UIDs. Attribution uses the **effective** UID, not proc-directory ownership or a current username lookup. The optional collector checks process start time around bounded reads and requires a conservative positive host PID view plus the full identity UID map. Missing/denied/remapped namespaces remain unknown. A known UID assignment also requires the same process start/UID at both observed interval endpoints. PID reuse or a UID change cannot silently assign the bridging interval to the new owner.

If enumeration or any process's memory is incomplete, the qualifying GPU interval goes wholly to the unknown bucket instead of guessing how many holders should share it. If enumeration/memory are complete but one holder's identity is unavailable, its equal share remains unknown while verified peers keep theirs. Duplicate owner records are not double-counted. Work is bounded to 64 GPUs, 128 owners per reading and 128 known UIDs per GPU/minute; overflow becomes unknown rather than unbounded state.

NVML's process-list completeness is separate from process-name visibility. An isolated PID namespace can have a complete driver owner list but no verified UID mapping. SMI fallback lists compute applications without proving all graphics/compute owners, so its ownership interval stays unknown. No extra capabilities, host mounts or PID/UID namespace changes are requested. Real container/driver behavior still needs user validation.

Each observed interval uses the later sampled GPU/memory values; UID assignment requires stable endpoint identity. Sub-cadence allocations/exits are not timed exactly. Missing/invalid GPU readings, intervals over 1.5×sampling cadence and clock discontinuities do not fill gaps. Evidence is independent of whether the entire machine qualifies as idle: a busy peer protects shutdown while an idle holder on another GPU may still appear here.

## Storage, report boundaries and privacy

SQLite schema 6 stores independent one-minute per-GPU aggregates with scope, numeric UID shares, threshold and memory evidence. No attribution argv, arbitrary program names, usernames or PIDs are stored in these aggregates. Existing Phase 4 findings retain their separately approved PID/category evidence. Reports group UIDs within the home and keep explicit `synthetic` observations separate from verified host observations. UIDs are credentials at observation time, not permanent people; moving a home between hosts or reusing accounts changes their interpretation.

Orderly shutdown flushes only observed partial minutes, not the interval after the last sample. An abrupt crash can lose the pending minute. Daily retention removes old records (30 days by default). Disabling attribution stops new collection; already retained numeric UID records remain reportable until retention removes them. No earlier user history is invented during migration.

Date filters proportionally prorate boundary-minute statistics and mark them approximate. Full-record maxima remain full-record maxima; exact sub-minute event timing is unavailable. Reports sum only observed shares, not the span between first/last records, which can include gaps.

Report JSON schema 2 gains these additive fields:

| Field | Meaning |
| --- | --- |
| `attribution_schema_version` | `1` |
| `attribution_record_count` | Retained GPU/minute records overlapping the range |
| `attribution_gpu_seconds` | Total selected known + unknown GPU time shares |
| `user_attribution` | Grouped numeric UID/null unknown rows, with scope, time and memory evidence |
| `attribution_notes` | Identity, privacy, splitting and boundary qualifications |

Rows include `uid`, `scope`, `gpu_seconds`, `gpu_hours`, `gpus`, `memory_mib_seconds` (null if incomplete), `known_memory_mib_seconds`, `unknown_memory_gpu_seconds`, `max_reported_process_memory_mb`, original `first_record_start`/`last_record_end`, `range_clipping_approximate`, `unknown_reasons` and `holding_memory_thresholds_mb`. Reasons are fixed categories: `identity_unavailable`, `owners_incomplete`, `memory_incomplete`, `owner_limit`.

For a quick synthetic verification on Mac/Linux from the development checkout:

```sh
python scripts/check_observability_memory.py
```

It uses an actual daemon with FakeClock/explicit synthetic UIDs and a real temporary loopback exporter child. It asserts two 1,800-GPU-second shares, unchanged metric counters, graceful exporter termination and separate RSS gates. It enables no real provider, notification or hook and deletes its temporary state. Default bundled notebook scenarios have no verified real UID, so opt-in mock monitoring may correctly show unknown ownership rather than a guessed account.

Sources checked 2026-12-06: [Linux process status](https://docs.kernel.org/filesystems/proc.html), [UID namespaces/maps](https://man7.org/linux/man-pages/man7/user_namespaces.7.html), [NVML process memory](https://docs.nvidia.com/deploy/nvml-api/latest/api/structnvmlProcessInfo__t.html), [NVIDIA host-PID limitation](https://github.com/NVIDIA/nvidia-docker/issues/1483). See the [Phase 5 report](reports/phase-5.md) for automated evidence and remaining hardware limitations.
