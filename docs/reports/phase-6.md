# Phase 6 report — release

Date: 2026-12-06. **Phase 6 is complete: version 0.1.0 is published on TestPyPI and the fresh-container install passed.** [Release attempt 3](https://github.com/MrMithun101/idlestop/actions/runs/47708322171/attempts/3) used the original reviewed source `12de1f5949384fbfed3fa72c78327cea43180269` and artifacts. Phase 6 was authorized in [D-058](../../DECISIONS.md#d-058-prepare-010-with-testpypi-acceptance-before-stopping). Work stops before Phase 7; earlier live GPU/RunPod/phone checks remain pending.

## What was built

- Version **0.1.0**, release metadata and initial changelog. Runtime dependencies and enforcement behavior retain their earlier contracts. The source archive excludes internal planning, phase reports, benchmarks, decision history and GitHub configuration; the wheel contains only runtime/package metadata and bundled data.
- README for new users: pitch plus dollar example in its first three lines, actual CLI GIF, TestPyPI installation, RunPod/AWS/Linux quickstarts of at most five commands, detection rules, safety, configuration, FAQ and contributing links. Current TestPyPI availability is distinguished from pending production publication. Detailed prior operations guidance remains in `docs/usage.md`.
- Real VHS-recorded offline GIF and reproducible tape/manual workflow, official checksum verification, explicit encoder/fonts and visual review. It shows synthetic training finishing, idle qualification and $15.00 / $14.67 estimates at a hypothetical $2/hour.
- Contributor guide, structured bug/feature templates, disabled blank issues, and four actual `good first issue` tickets with bounded scopes and acceptance checks.
- Dry-run-only RunPod startup wrapper and template integration guidance. It preserves application argv, requires writable persistent state, refuses enforcing/terminate config and uses the caller's application as the main process. It does not install dependencies or replace Jupyter/SSH setup implicitly.
- Explicit trusted publishing workflow: separate build/test and OIDC publisher jobs, TestPyPI default/main-only environment, version/ref validation, strict metadata checks and a pinned official publisher action. Ordinary pushes/PRs/tags publish nothing. Production publication additionally requires an explicit matching tag and dispatch.
- Fresh rootless installed-wheel checks in CI and before publication. After publication, direct `pip install` from TestPyPI, matching artifact SHA-256 and installed-file RECORD hashes, then the same offline runtime checks. Runtime has no external networking, provider action or notification.

## Files added or changed

| Files | Purpose |
| --- | --- |
| `pyproject.toml`, `src/idlestop/__init__.py` | Version, package metadata, dev metadata validator and source-archive boundaries |
| `README.md`, `CHANGELOG.md`, `CONTRIBUTING.md` | Release entry point, user-visible changes and contributor workflow |
| `.github/ISSUE_TEMPLATE/{bug_report,feature_request,config}.yml` | Structured, secret-conscious issue reporting |
| `.github/workflows/{ci,release,demo}.yml` | Installed-package acceptance, explicit trusted publishing and reproducible GIF recording |
| `docs/{usage,releasing,runpod-startup,starter-issues,demo}.md` | Operational detail, exact publisher setup, startup and contributor examples |
| `docs/demo.tape`, `docs/demo.gif` | Reproducible recording input and inspected actual CLI output |
| `scripts/runpod-start.sh` | Dry-run startup wrapper |
| `scripts/{prepare_release_check,verify_installed_release}.py` | Minimal artifact context, package integrity and literal README command checks |
| `tests/integration/Release.Dockerfile`, `tests/release_fixture/sitecustomize.py` | Fresh ordinary installs and explicit synthetic prerequisites, kept out of runtime wheel |
| `DECISIONS.md`, `docs/reports/{phase-5,phase-6}.md` | User choices, prior approval and this handoff |
| `docs/benchmarks/phase-6-release.json` | Exact release source/run/hash and acceptance evidence |

## How to try it

Create and activate a virtual environment, then run the README's current TestPyPI install block exactly:

```sh
python3 -m venv /tmp/idlestop-try
. /tmp/idlestop-try/bin/activate
python -m pip install 'nvidia-ml-py>=12.535.133,<14' 'typer>=0.15,<0.20' 'click>=8.1,<8.2' 'rich>=13.9,<15' 'PyYAML>=6.0.2,<7' 'pydantic>=2.9,<2.12' 'httpx>=0.27,<0.29' 'anyio>=4,<4.13'
python -m pip install --index-url https://test.pypi.org/simple/ --no-deps --only-binary=:all: idlestop==0.1.0
idlestop --version
idlestop demo --price 2 --seconds 0
```

The published package is [idlestop 0.1.0 on TestPyPI](https://test.pypi.org/project/idlestop/0.1.0/). Its wheel and source archive were independently downloaded and matched the reviewed SHA-256 values below.

Expected after installation: version `0.1.0`, $15.00 estimated qualified-idle waste, $14.67 estimated would-have-saved, no real action. Dependencies come from production PyPI separately; there is no mixed-index resolution. A GPU is unnecessary for this demo.

For full release reproduction, from a clean checkout with `.[dev]` installed and a clean `dist/`:

```sh
ruff check src tests scripts
ruff format --check src tests scripts
mypy --strict src/
pytest --cov=idlestop --cov-report=term-missing
python -m build
python -m twine check --strict dist/*
python scripts/prepare_release_check.py dist /tmp/idlestop-release-context
docker build --build-arg PACKAGE_SOURCE=testpypi -f tests/integration/Release.Dockerfile -t idlestop-testpypi-check /tmp/idlestop-release-context
docker run --rm --network none --cap-drop ALL --security-opt no-new-privileges idlestop-testpypi-check
```

Use a new context directory for repeats. See [releasing](../releasing.md) for exact trusted-publisher settings and workflow dispatch; do not re-upload changed files as 0.1.0. See the [RunPod startup guide](../runpod-startup.md) before integrating the wrapper into a real template.

## Test results and acceptance

Actual local Python 3.12.5 pytest summary:

```text
Required test coverage of 75.0% reached. Total coverage: 91.59%
============================= 473 passed in 47.04s =============================
```

- Ruff passes; 94 Python files formatted. Strict mypy passes all 42 source files. Separate core coverage gates: detector 100%, policy 100%, cost 99%. `sh -n` and official checksum-verified actionlint 1.7.12 pass.
- Local build and Twine 7 strict checks pass for wheel and source archive; all 208 local Markdown targets/anchors pass. Final source archive includes the GIF/guides and excludes internal phase/benchmark records; runtime wheel excludes acceptance fixtures.
- An independent fresh local environment installed the wheel normally and reproduced the exact demo totals. No source/import-path override was needed.
- Actual GIF recording [run 47707616044](https://github.com/MrMithun101/idlestop/actions/runs/47707616044) passed. Final frame visually inspected at 1100×560; GIF SHA-256 `fb6d12a5a45278f59507d3ec70887927ba1b07defa8406ab50539586ba8c7e59`.
- All seven [release-commit CI jobs passed](https://github.com/MrMithun101/idlestop/actions/runs/47708000138) on `12de1f5949384fbfed3fa72c78327cea43180269`: quality, tests on Python 3.9–3.12, rootless integration/memory/actual Prometheus acceptance, and ordinary installed-wheel/literal quickstarts. Installed-file hashes matched the reviewed wheel at UID 10001 with external networking disabled.
- [TestPyPI release run 47708322171, attempt 3](https://github.com/MrMithun101/idlestop/actions/runs/47708322171/attempts/3): **build passed; OIDC publish passed; fresh-container TestPyPI install passed**. The successful original build and reviewed artifacts were reused. Publish job **146397308874** and fresh-install job **146397520904** both succeeded. Acceptance completed at **2026-12-06 23:25:56 America/Toronto** (2026-12-07 04:25:56 UTC).
- Reviewed local and actual CI release artifacts have identical SHA-256 values: wheel `f6e6bc151954958f3cea9e2f68fe97d22d7614c3a98d8353f079d6803620a8d9`; source archive `ec7b69fbbc96bd70fdafcb300044f0ac486a729fdfe694c80c1b556860528abb`.

### Publisher resolution and actual installed-package acceptance

The initial two attempts returned `invalid-publisher`. Authenticated inspection was first gated by account email activation. After the owner completed verification, the Publishing page showed **no active or pending publisher**. There was no saved entry to correct. The owner then explicitly approved submitting the prepared entry: project `idlestop`, owner `MrMithun101`, repository `idlestop`, workflow filename `release.yml`, environment `testpypi`. The exact newly saved pending row was visibly verified before retrying. [D-062](../../DECISIONS.md#d-062-register-the-missing-testpypi-publisher-after-inspecting-the-account) records this resolution.

`gh run rerun 47708322171 --failed` created attempt 3 on the original reviewed commit. No package rebuild, source mutation or permanent credential fallback was needed. Both public distribution files match the local reviewed artifacts exactly. No production PyPI dispatch, version tag or GitHub release was created.

| Acceptance | Actual result |
| --- | --- |
| Registry upload | Wheel and source archive accepted; project JSON HTTP 200 |
| Wheel SHA-256 | `f6e6bc151954958f3cea9e2f68fe97d22d7614c3a98d8353f079d6803620a8d9` |
| Source archive SHA-256 | `ec7b69fbbc96bd70fdafcb300044f0ac486a729fdfe694c80c1b556860528abb` |
| Independent verification | Both files downloaded from TestPyPI's file host; bytes match registry and reviewed hashes |
| Ordinary index installation | Direct `pip install --index-url https://test.pypi.org/simple/ --no-deps --only-binary=:all: idlestop==0.1.0` in a fresh container; dependencies separately installed from PyPI |
| Installed-file integrity | Every hashed file in the reviewed wheel RECORD matches the installed package |
| Runtime | UID **10001**; `/usr/local/lib/python3.12/site-packages/idlestop`; no source checkout/editable install |
| Runtime isolation | `--network none --cap-drop ALL --security-opt no-new-privileges` |
| Literal offline README demo | Version 0.1.0; **$15.00 / $14.67** estimates; no runtime home created |
| RunPod/AWS/Linux README blocks | Passed verbatim with explicitly synthetic GPU/provider prerequisites; normal config, background daemon, storage and controls |
| Startup wrapper | Application argument with spaces preserved; enforcing config refused; monitors cleaned up |

The actual acceptance JSON and release manifest were downloaded from the successful workflow artifact and checked against the independent registry downloads. The evidence is recorded in [phase-6-release.json](../benchmarks/phase-6-release.json), including the original failures, final job IDs, upload timestamps, hashes and exact acceptance output. No email address, verification token, password or private account history is stored. Historical account blockers are resolved; no further account-side step is pending for Phase 6.

The README provider blocks run literally with **synthetic GPU/provider prerequisites**, while installed CLI/config/daemon/storage/status/report/control behavior is real. The startup wrapper preserves an argument containing spaces, starts/stops monitoring and refuses enforcing config. This does not establish actual NVML, credentials, persistent mounts, template services, phone delivery or cloud shutdown. The offline README demo itself uses no injected fixture or source checkout.

## Decisions made

- [D-058: release scope and owner-configured TestPyPI publisher](../../DECISIONS.md#d-058-prepare-010-with-testpypi-acceptance-before-stopping)
- [D-059: four bounded real contributor tickets](../../DECISIONS.md#d-059-four-small-verifiable-contributor-tickets)
- [D-060: explicit isolated trusted publishing](../../DECISIONS.md#d-060-explicit-isolated-trusted-publishing)
- [D-061: installed paths and honest hardware acceptance boundaries](../../DECISIONS.md#d-061-verify-installed-release-paths-without-claiming-live-hardware-acceptance)
- [D-062: register the missing publisher with explicit owner approval](../../DECISIONS.md#d-062-register-the-missing-testpypi-publisher-after-inspecting-the-account)

The owner approved the exact publisher registration and explicitly authorized TestPyPI upload. Registration, upload and fresh-container acceptance succeeded. No permanent credentials were requested or stored. GitHub remains private; the TestPyPI wheel and source archive are publicly downloadable. The four real tickets are [#1](https://github.com/MrMithun101/idlestop/issues/1), [#2](https://github.com/MrMithun101/idlestop/issues/2), [#3](https://github.com/MrMithun101/idlestop/issues/3) and [#4](https://github.com/MrMithun101/idlestop/issues/4).

## Known limitations / open questions

- Live GPU/NVML/PID-UID alignment, ntfy phone delivery and actual RunPod enforcement remain the earlier user-run acceptance checks. Phase approvals and synthetic prerequisites do not establish these results. No real provider stop/delete or valuable-data hook ran in this phase.
- Production PyPI is not published, no production tag/release was created, and GitHub visibility is unchanged. Private repository links and the GIF are not anonymously accessible from TestPyPI. The public TestPyPI wheel and source archive are downloadable independently.
- TestPyPI may prune accounts/projects. It proves packaging and installation, not provider reliability, stopped-state confirmation or reduced billing. Accepted requests and savings retain their documented estimated semantics.
- Physical quickstarts require the stated driver/device, metadata/permission, environment and mount prerequisites. The generic Linux block intentionally uses `provider: none`; it monitors only. The wrapper intentionally refuses an enforcing config; enforcement needs separately reviewed setup.
- Local Docker became unresponsive after disk exhaustion during recording setup. Task-generated cache/obsolete test environment were removed to recover space; unrelated images/containers/services were not deleted or restarted. Fresh GitHub runners supplied the isolated container evidence. Current recording uses a lean host-based VHS workflow rather than that failed local image build.
- No new 30-minute CPU measurement was required or claimed. Earlier monitor RSS/CPU budgets, transient SDK helper and additional long-lived exporter/Prometheus memory limits remain disclosed in the Phase 1/3/5 reports. Release checks do not erase these limits.
- Vast remains separate Phase 3b. Starter tickets describe future contributions, not completed features. There is no new provider adapter, systemd installer, log rotation implementation or dashboard in this release.

**Phase 6 meets its TestPyPI definition of done. Work stops here with this report before Phase 7.**

## Approval record

Mithun approved Phase 6 and requested Phase 7 in chat on 2026-12-06, with small, frequent commits and a Phase Report before any Phase 8 work.
