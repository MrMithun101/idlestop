# Releasing idlestop

The authorized supervised beta candidate is **0.1.2b1 on TestPyPI**, including Phase 11 recovery fixes and self-contained beta docs. Phase 12 uses the existing installed-wheel checks, thirty-minute gate, trusted publisher and fresh TestPyPI install. The user will run the live RunPod trial and return sanitized results; publication does not complete live acceptance or independent-user feedback. GitHub remains private; TestPyPI wheel/source contents are public. No production PyPI action is included. Historical 0.1.0/0.1.1 files are immutable.

## Trusted publisher identity

The publisher registered for 0.1.0 uses these settings. A version bump uses that same authority. If registration needs repair, sign into your own [TestPyPI account](https://test.pypi.org/account/login/) and inspect the existing project's Publishing settings before creating anything:

| Field | Value |
| --- | --- |
| PyPI project name | `idlestop` |
| Owner | `MrMithun101` |
| Repository name | `idlestop` |
| Workflow name (filename) | `release.yml` |
| Environment name | `testpypi` |

The workflow filename is **not** `.github/workflows/release.yml`. No API token or password belongs in GitHub secrets, chat, YAML or a command. For a genuinely new project, the [pending publisher form](https://test.pypi.org/manage/account/publishing/) uses the same settings and the owner's account email if requested. Existing projects use project Publishing settings. TestPyPI can prune projects/accounts; inspect registration if a later run is rejected. The GitHub `testpypi` environment restricts deployments to `main`.

## Prepare and review

From a clean checkout with development dependencies installed:

```sh
ruff check src tests scripts
ruff format --check src tests scripts
mypy --strict src/
pytest --cov=idlestop --cov-report=term-missing
python -m build
python -m twine check --strict dist/*
```

Use a clean `dist/` with exactly the intended wheel and source archive. Review `tar -tzf dist/idlestop-0.1.1.tar.gz` and `unzip -l dist/idlestop-0.1.1-py3-none-any.whl`. The wheel includes runtime source, bundled scenarios/prices and license metadata. The source archive also includes tests, scripts and public guides, but excludes internal build specifications, phase reports, decision logs, benchmark records and GitHub configuration. No runtime home, credential, database or environment file belongs in either archive.

Check four-version CI and rootless acceptance on the exact commit. The explicit release workflow independently runs lint, types, tests, core coverage, build, strict metadata checks, installed commands and the resource gate below. Its separate OIDC-enabled job can publish only after that build succeeds. Normal pushes, pull requests and tags never publish. Only the publish job receives `id-token: write`; no permanent index credential is used. The publisher action has an immutable revision. Existing versions are not skipped or overwritten.

## Thirty-minute installed-wheel resource gate

Before publishing, the same prepared release image runs the **actual installed wheel** for 1800 real seconds as UID 10001, with external networking/capabilities disabled. Every reviewed wheel file is verified before and after measurement. The benchmark uses a fresh temporary home, one synthetic GPU, RealClock, ten-second sampling and default diagnosis, without configured notifications or a live provider. The external benchmark sampler is separate from the measured CLI child.

`verify_release_benchmark.py` checks version, duration, workload and raw CPU/RSS evidence: CPU below 1% of one core and monitor peak RSS below 60,000,000 bytes. It recomputes CPU percentage and checks the high-water mark against the RSS trace. Missing, short, inconsistent or over-budget evidence blocks publication. The build job allows fifty minutes for preparation, measurement and artifacts. The `release-resource-benchmark` artifact preserves full JSON, manifest, source revision, wheel hash and driver hash; failed validation still records available evidence.

Normal CI runs a ten-second `--smoke`. That output has `release_gate_pass: false` and cannot replace the explicit release's thirty-minute gate. Measurements cover the stated synthetic workload, not every GPU/process count or real NVML behavior. Helpers/exporter retain their separately disclosed aggregate-memory limits.

## TestPyPI publish

After confirming publisher identity and reviewing the distributions:

```sh
gh workflow run release.yml --ref main -f target=testpypi -f version=0.1.2b1
gh run list --workflow release.yml --limit 1
gh run watch RUN_ID --exit-status
```

Use the actual returned run ID. Successful upload is not installation acceptance: the dependent TestPyPI job must pass too. Record source revision, run, hashes, resource trace and acceptance result in the Phase Report. Do not upload modified artifacts under an accepted version; index files cannot be replaced. A subsequent package change needs a new version.

## Fresh-container TestPyPI installation

Install runtime dependencies **separately from production PyPI**; fetch only idlestop from TestPyPI with `--no-deps --only-binary=:all:`. Do not combine indexes with `--extra-index-url`.

Use the exact reviewed release checkout and its clean artifacts. The manifest supplies the version/filename. The installer downloads that wheel once, rejects hash or metadata mismatches, then installs the **same verified local file** with index access disabled. It clears ambient pip index/config overrides. `PACKAGE_SOURCE=local` verifies the local wheel before upload with the same runtime checks. Build a minimal context containing the reviewed wheel, dependency list, README, verification drivers and synthetic fixtures:

```sh
python scripts/prepare_release_check.py dist /tmp/idlestop-release-context
docker build --build-arg PACKAGE_SOURCE=testpypi -f tests/integration/Release.Dockerfile -t idlestop-testpypi-check /tmp/idlestop-release-context
docker run --rm --network none --cap-drop ALL --security-opt no-new-privileges idlestop-testpypi-check
```

Choose a fresh context path when repeating. The release workflow performs local acceptance before upload and TestPyPI acceptance afterward, saving JSON and the SHA-256 manifest. Runtime uses UID 10001, an ordinary wheel install and no source/editable paths. Reviewed-file hashes are checked before package code imports. The actual offline demo reports $15.00 / $14.67 at hypothetical $2/hour and creates no runtime home. RunPod/AWS/Linux README commands use **explicit synthetic GPU/provider prerequisites**, normal config, a real local daemon/SQLite/status/report/stop and a provider-action sentinel. The wrapper preserves application arguments and refuses enforcing config. Vast uses intercepted HTTP. No live provider action is permitted.

Physical GPU/provider checks remain separate: mocks cannot establish NVML compatibility, credentials/permissions, storage, template services, phone delivery, shutdown or billing. Use the [GPU](manual-gpu-check.md), [ntfy](notifications.md), [RunPod](manual-runpod-check.md) and [Vast](manual-vast-check.md) checklists in the intended environment.

## Offline beta manual and shareable bundle

Run `python scripts/build_beta_docs.py --check` before building. The checked HTML, Markdown entry guide and source-hash manifest under `idlestop/data/beta` are included in the wheel. No documentation server, account or runtime renderer is needed. The generator uses a pinned development-only Markdown renderer, embeds styles, omits remote images/scripts and rewrites local guide links internally. Internal reports/plans/decisions are excluded; optional repository-only references are clearly labeled.

After the artifact is reviewed:

```sh
python scripts/prepare_beta_bundle.py dist /tmp/idlestop-beta-0.1.2b1.zip
```

Use a fresh output path. The ZIP contains the exact reviewed wheel/source archive, standalone manual, runtime requirements, checksums and a local verifier. Forward it through the agreed tester channel with its separately recorded ZIP hash; private GitHub artifacts alone are not accessible to unauthenticated testers. The public wheel also provides the manual before installation through download/extraction. Do not send private reports, credentials or raw trial state in the bundle.

## Reproduce historical 0.1.1 acceptance

Use reviewed release checkout `11e4f6222ba907a11cefb0910719be8fd983bed3` and its matching 0.1.1 artifacts. That version predates the Phase 11 recovery repairs and the beta manual; it is not this supervised beta.

## Reproduce historical 0.1.0 acceptance

Use original reviewed checkout `12de1f5949384fbfed3fa72c78327cea43180269` and its clean 0.1.0 artifacts. Its driver predates Vast and the new resource gate. Do not compare a current beta wheel/context with historical 0.1.0. Historical versions are not overwritten.

## Production PyPI (later, explicit action)

Production requires its own publisher on **pypi.org**, the `pypi` GitHub environment and appropriate deployment restrictions. Complete live provider/storage checks and choose public documentation access before choosing production publication. It additionally requires the matching reviewed `vVERSION` tag and explicit workflow dispatch with `target=pypi`; the workflow rejects branch/mismatched-tag attempts. Phase 10 does not create that tag, register production authority or dispatch production publication.

Sources checked 2026-12-07: [TestPyPI dependency isolation](https://packaging.python.org/en/latest/guides/using-testpypi/), [trusted publishing](https://docs.pypi.org/trusted-publishers/using-a-publisher/). The existing publisher registration/release baseline is recorded in the historical Phase 6 report; only the approved TestPyPI version changes here.
