# Phase 10 report — stable 0.1.1 TestPyPI release

Date: 2026-12-07. **Complete. Stable [0.1.1 is published on TestPyPI](https://test.pypi.org/project/idlestop/0.1.1/), its exact installed wheel passed the full thirty-minute resource gate, and a fresh-container TestPyPI install passed.** Mithun approved stable 0.1.1, a final-runtime thirty-minute benchmark, TestPyPI publication and fresh-container installation. [D-071](../../DECISIONS.md#d-071-phase-10-prepares-and-publishes-stable-011-to-testpypi) records that authorization. GitHub stays private; TestPyPI contents are public. No production PyPI or live provider action is included. Phase 11 has not started.

## What was built

- Stable **0.1.1**, incorporating the approved operator examples, Vast adapter and Phase 9 reliability repairs. The only application-source change in this phase is the version constant; detection, enforcement, data schema, pricing, notifications and exporter behavior retain the approved implementation.
- A version-aware release installer. The reviewed manifest selects version/filename; TestPyPI supplies only idlestop, dependencies come separately from PyPI, and the downloaded wheel's SHA-256 and package metadata must match. Installation uses that **same verified local file** with index access disabled. Ambient pip configuration/index overrides are cleared; the former hardcoded 0.1.0 path is removed.
- A thirty-minute gate on the **actual installed release wheel** before publication. The unprivileged Linux container runs without external networking/capabilities, verifies reviewed wheel files before imports and before/after measurement, and records source revision, wheel hash, driver hash, versions and full RSS observations. CPU/RSS evidence is independently checked for duration, consistency and budget compliance. A short CI smoke has `release_gate_pass: false` and cannot replace the full gate.
- Release orchestration keeps build/test/benchmark separate from the existing OIDC publisher job. Its registered owner/repository/workflow/environment identity is unchanged. Normal pushes cannot publish, existing versions are not overwritten, and the post-publish job must install/hash-check the public TestPyPI wheel in a new image.
- Updated README, changelog, release/provider/usage guides and Vast checklist for 0.1.1, with an explicit path for reproducing historical 0.1.0.

## Files added or changed

| Files | Purpose |
| --- | --- |
| `pyproject.toml`, `src/idlestop/__init__.py`, `CHANGELOG.md` | Stable version and incorporated changes |
| `scripts/install_release_wheel.py`, `tests/integration/Release.Dockerfile` | Exact manifest-selected download/hash/metadata verification and local installation |
| `scripts/verify_installed_release.py`, `prepare_release_check.py` | Reusable installed-file verification and complete minimal image context |
| `scripts/verify_release_benchmark.py` | Actual installed-wheel resource gate and explicit nonqualifying smoke mode |
| `tests/unit/test_release_installer.py`, `test_release_benchmark.py` | Thirty new installer/integrity/resource-gate cases, without real pip/network mutations |
| `.github/workflows/{ci,release}.yml` | Short driver CI smoke, full pre-upload gate, recorded benchmark artifact and stable version input |
| `README.md`, `DECISIONS.md`, `docs/{releasing,providers,usage,manual-vast-check}.md` | Release instructions, index boundaries and verification decisions |
| Phase 9 approval record, this report and Phase 10 evidence | Approval and completed release provenance |

## How to try it

Create a fresh virtual environment and follow the exact two-stage [README installation](../../README.md#install-and-try-it): runtime dependencies from PyPI, then only `idlestop==0.1.1` from TestPyPI with no dependency resolution. Do not combine indexes. With runtime dependencies already present:

```sh
python -m pip install --index-url https://test.pypi.org/simple/ --no-deps --only-binary=:all: idlestop==0.1.1
idlestop --version
idlestop demo forgotten_jupyter --seconds 0 --price 2
idlestop doctor --mock active_training
```

Expect `0.1.1`. The demo/doctor commands above use synthetic data. Real `test-stop` still executes the actual configured hook; use the disposable [RunPod](../manual-runpod-check.md) or [Vast](../manual-vast-check.md) checklist before real enforcement. No live acceptance is inferred from this release.

To reproduce release verification, use the exact release source revision `11e4f6222ba907a11cefb0910719be8fd983bed3` and its matching artifacts. [The release guide](../releasing.md) describes context creation, local-versus-TestPyPI installation, trusted publishing and historical 0.1.0 reproduction. Do not republish modified artifacts under 0.1.1.

## Test results

Actual local Python 3.12.5 summary:

```text
Required test coverage of 75.0% reached. Total coverage: 92.23%
============================= 636 passed in 50.83s =============================
```

- **Thirty new release cases:** local/index versions, verified-file installation, wrong hash/filename/metadata, unexpected/missing downloads, invalid manifests, stale versions, short/missing/nonfinite/inconsistent traces, CPU/RSS over budget and smoke-versus-release separation. No real pip installation or network call occurs in these unit tests.
- Ruff check/format passes **105 Python files**; strict mypy passes **43 application source files**. Detector/policy coverage is **100%**, cost **99%**. Default runtime policies are unchanged.
- All eight [exact-release pre-publication CI jobs passed](https://github.com/MrMithun101/idlestop/actions/runs/47767070877): Python 3.9–3.12, quality, rootless suite, installed-wheel acceptance and operator examples. Every Python version passes 636 tests; Linux coverage ranges from 93.45% to 93.48%.
- The fresh local-wheel image passes actual installed-file hashes, literal README quickstarts, bundled demos, guarded startup wrapper and the intercepted Vast/daemon path as UID 10001. Its ten-second resource-driver smoke is valid evidence of driver operation, explicitly **not** a release-gate pass.
- Local wheel/source builds and strict Twine checks pass. The wheel includes Vast and the staggered GPU scenario; the source archive includes new verifiers/tests. Internal reports, decision logs and benchmark records remain excluded. Local and CI wheel hashes match. Rebuilding after adding this report/evidence preserves both published artifact hashes because those internal records are excluded.
- README/release-guide/checklist shell blocks and embedded Python parse. All **278 local Markdown targets/anchors pass**; verification is recorded in the [release evidence](../benchmarks/phase-10.json).

Repeat local checks without publishing:

```sh
ruff check src tests scripts
ruff format --check src tests scripts
mypy --strict src/
pytest --cov=idlestop --cov-report=term-missing --cov-report=xml
python -m build
python -m twine check --strict dist/*
```

## Thirty-minute installed-wheel measurement

The [release run](https://github.com/MrMithun101/idlestop/actions/runs/47767593363) measured the final installed 0.1.1 wheel **before upload** and passed. The [raw benchmark record](../benchmarks/phase-10-release-benchmark.json) preserves the complete RSS trace, dependency versions, source/wheel/driver hashes and file checks. The [release evidence](../benchmarks/phase-10.json) binds the local build, CI artifacts, benchmark, public downloads and fresh-container acceptance.

| Measurement | Observed |
| --- | --- |
| Elapsed real time | 1800.2807 seconds |
| CPU time | 0.510402 seconds |
| CPU, one core | **0.02835%** (limit <1%) |
| Peak monitor RSS | **42,446,848 bytes / 42.4 MB** (limit <60,000,000 bytes) |
| Mean steady RSS | 42,433,712.55 bytes |
| Runtime | Linux x86_64, Python 3.12.16, UID 10001 |
| Installed distribution | 0.1.1 in normal `site-packages` |
| Reviewed files | Verified before imports and before/after measurement |

This is the actual final release wheel, not the earlier checkpoint or ten-second smoke.

The scope is one synthetic GPU, RealClock, ordinary CLI startup/shutdown, ten-second sampling and default diagnosis, without configured notification channels or live providers. The monitor budget remains CPU below 1% of one core and peak RSS below 60,000,000 bytes. The external benchmark sampler is excluded. Separate SDK helpers/exporter retain their previously disclosed combined-memory limits; this is not a worst-case or real-NVML benchmark.

## Publication and fresh-container acceptance

All three [release jobs passed](https://github.com/MrMithun101/idlestop/actions/runs/47767593363): build with full resource gate, trusted publication, and fresh TestPyPI installation. Published [0.1.1](https://test.pypi.org/project/idlestop/0.1.1/) comes from source `11e4f6222ba907a11cefb0910719be8fd983bed3`. The local build, CI artifacts, TestPyPI metadata and independently downloaded public files have identical SHA-256 values:

| Artifact | SHA-256 |
| --- | --- |
| `idlestop-0.1.1-py3-none-any.whl` | `cf1e6b2578d854b63d95b3a44211bad65036b34682faebbfddb6027112c00cf9` |
| `idlestop-0.1.1.tar.gz` | `25d03bac83bb16c72d24176d724f1953a2cfd79e754adfd0e4503abb0d8dca61` |

The post-publish image downloaded 0.1.1 from TestPyPI, verified the reviewed SHA-256, installed that same file and passed as UID 10001 with every installed wheel file matching. Actual checks covered literal README offline/RunPod/AWS/Linux quickstarts with synthetic prerequisites, the bundled staggered demo, startup-wrapper guards/cleanup and the intercepted Vast daemon/action-worker path. That separate Vast startup check observed 51,720,192 bytes peak RSS; it is not a duration CPU benchmark or live-provider acceptance.

Independent TLS-verified public downloads of both artifacts matched the reviewed bytes. Historical 0.1.0 wheel/source hashes were compared before and after publication and are unchanged. GitHub visibility was verified PRIVATE. No production index upload or new release tag is part of Phase 10. The local development environment was also refreshed from the verified public wheel.

## Decisions made

- [D-071: approved stable version, final benchmark and TestPyPI publication](../../DECISIONS.md#d-071-phase-10-prepares-and-publishes-stable-011-to-testpypi)
- [D-072: bind measurement, publication and index installation to reviewed bytes](../../DECISIONS.md#d-072-benchmark-and-install-the-same-reviewed-release-wheel)

## Known limitations / open questions

- Live GPU/NVML, PID/UID namespace alignment, provider permissions, shutdown/restart, storage, phone delivery and actual billing remain user-run acceptance. All provider/notification prerequisites here are synthetic; no real cloud stop/delete or valuable-data hook was used.
- The thirty-minute gate covers the declared single-GPU synthetic workload. It does not establish worst-case scaling, configured notification/provider CPU, actual NVML overhead or aggregate helper/exporter memory under the 60 MB monitor limit.
- Existing safety limitations remain: body progress budgets are not hard total HTTP deadlines; arbitrary unrecognized hook output and detached processes cannot be perfectly controlled; home locks do not coordinate all monitors on one target. Follow the provider/safety guides and keep one enforcing monitor per target.
- TestPyPI is public, separate from production PyPI, and can prune projects. GitHub stays private, so linked repository material may require access. Public wheels/source archives are distinct from access to the repository. Future package changes need a new version.
- Local Docker was not restarted or pruned. Actual fresh Linux/container evidence comes from GitHub runners. No production service, credential configuration, repository visibility or live provider state was changed.

**Phase 10 complete. Stopped before Phase 11.**


## Approval and next scope

Mithun approved Phase 10 and requested Phase 11 on 2026-12-07, then chose upgrade/recovery verification and fixes in unpublished `0.1.2.dev11`. [D-073](../../DECISIONS.md#d-073-phase-11-verifies-upgrades-and-interrupted-run-recovery) records the scope. No upload or live cloud action is included.
