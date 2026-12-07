# Changelog

## 0.1.2b1 — supervised beta candidate

- Includes the Phase 11 event-log recovery fixes.
- Bundled self-contained beta documentation and a shareable wheel/source/docs bundle.
- Pinned RunPod trial, normal-default observation plan and supervised dry-run feedback records.

RunPod live acceptance and independent beta feedback remain pending user-run observations.
TestPyPI publication is authorized after checks; production PyPI is not included.

## 0.1.2.dev11 — unreleased

- Preserve torn JSONL tails while replaying committed events on separate lines; tolerate invalid UTF-8 when reading logs.
- Serialize cooperating outbox writers and retain pending claims after fsync failure.
- Verify historical-schema upgrades, transaction rollback, real SIGKILL boundaries and offline daemon restart.
- Tested consistent WAL snapshot/restore examples and rollback guidance that preserve the current home.

No package upload or live cloud action.

## 0.1.1 — 2026-12-07

TestPyPI distribution; production PyPI remains a separate explicit action.

- Vast.ai Docker-instance support with pinned local identity, read-only setup checks and conservative stop/destroy handling.
- Guarded systemd example, staggered multi-GPU scenario, JSONL rotation guidance and validated PromQL examples.
- Strict shared GPU/inventory validation, fail-closed GCP disk checks, byte-level hook-secret redaction and bounded response-body progress.
- Version-aware release installation checks and a thirty-minute installed-wheel resource gate before publication.

The development entries below record the changes incorporated in this release.
Live GPU/provider/phone acceptance remains pending the documented user-run checks.

## 0.1.1.dev9 — unreleased

- Strict assigned-count validation and shared finite GPU evidence checks across setup, detection, diagnosis and attribution.
- Known hook secrets are redacted before UTF-8 decoding, including prefixes cut inside a multibyte character.
- Unknown GCP disk evidence blocks actions; documented persistent-disk defaults remain supported.
- Three-second response-body progress budgets supplement existing provider/auth/Slack inactivity and size limits, without claiming a hard total HTTP deadline.
- Performance verification distinguishes loaded source versions from installed distribution metadata.

No package upload or live cloud action is included.

## 0.1.1.dev8 — unreleased

Phase 8 adds Vast.ai support with official API research, mocked safety checks,
documentation and a manual acceptance checklist. No package upload or live cloud
action is included.

## 0.1.1.dev7 — unreleased

- Optional guarded dry-run systemd user unit, VM guide and real analyzer/foreground lifecycle checks.
- Seeded staggered two-GPU scenario with stable-inventory hand-offs, no machine warning/stop and exact zero waste assertions.
- User-owned JSONL rename/create rotation guide, retained archives and real follower/in-flight-writer verification.
- Five optional PromQL recording rules and seven official promtool cases covering price unknowns, stale/missing telemetry and counter epochs.

No package upload is part of this phase. The published 0.1.0 release remains available on TestPyPI.

## 0.1.0 — 2026-12-06

Initial release candidate for TestPyPI acceptance. Production PyPI publication is a separate explicit release action.

- NVIDIA NVML sampling, conservative nvidia-smi fallback, offline scenario demos, and rootless background monitoring without systemd.
- Configurable all-GPU idle qualification, startup grace, network/process keep-alives, pause/resume/cancel, and unknown-data protection.
- Historical price snapshots, estimated waste and savings reports, and Slack, Discord and ntfy notifications.
- Explicit RunPod, AWS EC2, GCP Compute Engine and Generic enforcement, warnings, cancellable countdowns, checkpoint hooks and bounded retries. Stop is the default; termination needs additional acknowledgement.
- Evidence-based workload findings and opt-in numeric effective-UID idle-holder attribution.
- Separate read-only Prometheus exporter with persistent counters and a documented metrics contract.
- Python 3.9–3.12 CI, mocked cloud operations, rootless container checks and a real isolated Prometheus scrape.

Linux with supported NVIDIA GPUs is the production target. macOS supports mock development. MIG utilization, AMD/Intel GPUs, Windows, Vast and Kubernetes are not supported. Live GPU/RunPod/phone acceptance remains pending the documented user-run checks; mocked tests do not establish physical shutdown or billing savings. Stopping can discard ephemeral data and leave storage charges. See the safety and provider guides before enforcement.
