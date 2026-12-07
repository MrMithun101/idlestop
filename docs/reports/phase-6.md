# Phase 6 report — release

Date: 2026-12-06. **Implementation and local/CI checks are ready; Phase 6 TestPyPI acceptance remains pending. Authenticated inspection is now blocked by TestPyPI primary-email verification; attempt 2 previously returned `invalid-publisher`. No package was uploaded, and the fresh-container TestPyPI job was skipped.** Phase 5 was approved and Phase 6 authorized in chat; scope and publisher setup are recorded in [D-058](../../DECISIONS.md#d-058-prepare-010-with-testpypi-acceptance-before-stopping). No Phase 7 work is authorized or included.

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

**The TestPyPI install command requires the publisher correction and successful upload below; it currently has no package to install (404).** For an immediate local trial, install the reviewed wheel from release run 47708322171 or use `python -m pip install -e .` in this checkout, then run the version/demo commands.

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
- Local build and Twine 7 strict checks pass for wheel and source archive; all 206 local Markdown targets/anchors pass. Final source archive includes the GIF/guides and excludes internal phase/benchmark records; runtime wheel excludes acceptance fixtures.
- An independent fresh local environment installed the wheel normally and reproduced the exact demo totals. No source/import-path override was needed.
- Actual GIF recording [run 47707616044](https://github.com/MrMithun101/idlestop/actions/runs/47707616044) passed. Final frame visually inspected at 1100×560; GIF SHA-256 `fb6d12a5a45278f59507d3ec70887927ba1b07defa8406ab50539586ba8c7e59`.
- All seven [release-commit CI jobs passed](https://github.com/MrMithun101/idlestop/actions/runs/47708000138) on `12de1f5949384fbfed3fa72c78327cea43180269`: quality, tests on Python 3.9–3.12, rootless integration/memory/actual Prometheus acceptance, and ordinary installed-wheel/literal quickstarts. Installed-file hashes matched the reviewed wheel at UID 10001 with external networking disabled.
- [TestPyPI release run 47708322171](https://github.com/MrMithun101/idlestop/actions/runs/47708322171): **build passed; publish failed again on attempt 2; fresh TestPyPI install skipped**. All repeated pre-upload tests, strict metadata and rootless installed-wheel checks passed. TestPyPI returned `invalid-publisher`: a valid OIDC token had no matching registered publisher. Project JSON returned 404 afterward, confirming no partial project/upload. This is not a passing TestPyPI install.
- Reviewed local and actual CI release artifacts have identical SHA-256 values: wheel `f6e6bc151954958f3cea9e2f68fe97d22d7614c3a98d8353f079d6803620a8d9`; source archive `ec7b69fbbc96bd70fdafcb300044f0ac486a729fdfe694c80c1b556860528abb`.

### Retry after the reported correction

The owner explicitly requested a retry after correcting and saving the TestPyPI publisher. `gh run rerun 47708322171 --failed` created **attempt 2** on the original reviewed source `12de1f5949384fbfed3fa72c78327cea43180269`; the successful build and its exact wheel/source artifacts were reused. No rebuild, source change or production publish was dispatched.

At **2026-12-06 23:14:36 America/Toronto** (2026-12-07 04:14:36 UTC), publish job **146393605362** again failed with `invalid-publisher`: the registry accepted the token as valid but found no matching publisher. The reported claims still matched the expected owner, repository, workflow filename, environment and main ref. Dependent fresh-container job **146393720131** was skipped, so installation from TestPyPI is **not verified**. The project's JSON endpoint still returned 404 after the retry.

Read-only browser inspection reached the TestPyPI login page rather than saved account settings. The saved publisher row therefore could not be compared with the workflow claims without the owner's sign-in. No password or token was requested in chat, no credential fallback was added, and no publisher permissions or repository settings were changed. At that point, account sign-in was needed before inspecting the registration. All earlier local/CI results remain valid; they are not presented as a successful TestPyPI install.

### Authenticated account inspection

After the owner signed in and returned browser control, the account's **Publishing** page redirected to **Activate your account**. TestPyPI explicitly stated that the primary email address must be verified before this action is allowed. The visible account status was **PRIMARY UNVERIFIED**. The saved publisher fields could not be inspected through this gate, so no registration mismatch has yet been diagnosed or corrected in the account UI.

The required next step is for the owner to follow the already-sent TestPyPI email-verification link, then return control. After activation, inspect the saved publisher row against the expected fields below and resolve any concrete mismatch before another publishing retry. No additional retry was dispatched while the account remained gated. No email address, verification token, password, or private account history is stored in this report or the release evidence. No publisher permissions or account settings were changed.

### Remaining account-side step

The owner reported registration complete and authorized upload. The registry's actual response still found no publisher matching `MrMithun101/idlestop`, workflow filename `release.yml`, environment `testpypi`, main branch. Review the saved pending publisher on **https://test.pypi.org/manage/account/publishing/** (not production PyPI), correct/save any mismatched field, then retry only the failed job with the same reviewed artifacts:

```sh
gh run rerun 47708322171 --failed
gh run watch 47708322171 --exit-status
```

The workflow then attempts the fresh-container TestPyPI acceptance automatically. Do not mark Phase 6 acceptance complete until that job passes and its evidence is recorded. The [official troubleshooting guide](https://docs.pypi.org/trusted-publishers/troubleshooting/#token-minting) describes this error as a claim/registration mismatch. The expected fields and exact workflow are already in [releasing.md](../releasing.md#one-time-testpypi-account-setup). No password, API token or private key is needed in chat or repository secrets.

The README provider blocks run literally with **synthetic GPU/provider prerequisites**, while installed CLI/config/daemon/storage/status/report/control behavior is real. The startup wrapper preserves an argument containing spaces, starts/stops monitoring and refuses enforcing config. This does not establish actual NVML, credentials, persistent mounts, template services, phone delivery or cloud shutdown. The offline README demo itself uses no injected fixture or source checkout.

## Decisions made

- [D-058: release scope and owner-configured TestPyPI publisher](../../DECISIONS.md#d-058-prepare-010-with-testpypi-acceptance-before-stopping)
- [D-059: four bounded real contributor tickets](../../DECISIONS.md#d-059-four-small-verifiable-contributor-tickets)
- [D-060: explicit isolated trusted publishing](../../DECISIONS.md#d-060-explicit-isolated-trusted-publishing)
- [D-061: installed paths and honest hardware acceptance boundaries](../../DECISIONS.md#d-061-verify-installed-release-paths-without-claiming-live-hardware-acceptance)

The owner reported registering the TestPyPI publisher and explicitly authorized upload after checks; the actual registry match remains unresolved. No credentials were requested or stored. GitHub remains private; no TestPyPI package has been uploaded. A successful future TestPyPI upload will be public. The four real tickets are [#1](https://github.com/MrMithun101/idlestop/issues/1), [#2](https://github.com/MrMithun101/idlestop/issues/2), [#3](https://github.com/MrMithun101/idlestop/issues/3) and [#4](https://github.com/MrMithun101/idlestop/issues/4).

## Known limitations / open questions

- Live GPU/NVML/PID-UID alignment, ntfy phone delivery and actual RunPod enforcement remain the earlier user-run acceptance checks. Phase approvals and synthetic prerequisites do not establish these results. No real provider stop/delete or valuable-data hook ran in this phase.
- Production PyPI is not published, no production tag/release was created, and GitHub visibility is unchanged. Private repository links and the GIF are not anonymously accessible from TestPyPI. After successful upload, public package code/source archives will be downloadable independently.
- TestPyPI may prune accounts/projects. It proves packaging and installation, not provider reliability, stopped-state confirmation or reduced billing. Accepted requests and savings retain their documented estimated semantics.
- Physical quickstarts require the stated driver/device, metadata/permission, environment and mount prerequisites. The generic Linux block intentionally uses `provider: none`; it monitors only. The wrapper intentionally refuses an enforcing config; enforcement needs separately reviewed setup.
- Local Docker became unresponsive after disk exhaustion during recording setup. Task-generated cache/obsolete test environment were removed to recover space; unrelated images/containers/services were not deleted or restarted. Fresh GitHub runners supplied the isolated container evidence. Current recording uses a lean host-based VHS workflow rather than that failed local image build.
- No new 30-minute CPU measurement was required or claimed. Earlier monitor RSS/CPU budgets, transient SDK helper and additional long-lived exporter/Prometheus memory limits remain disclosed in the Phase 1/3/5 reports. Release checks do not erase these limits.
- Vast remains separate Phase 3b. Starter tickets describe future contributions, not completed features. There is no new provider adapter, systemd installer, log rotation implementation or dashboard in this release.

**Work stops here before Phase 7. Phase 6 remains unaccepted until the account-side publisher match and real TestPyPI installation succeed.**
