# Releasing idlestop

Version 0.1.0 is published on TestPyPI. The current 0.1.1.dev7 checkout is unpublished; no Phase 7 upload is authorized. The repository stays private. Uploading a distribution makes its contents publicly downloadable; it does not grant access to this repository. Production PyPI is a separate explicit dispatch and is not implied by TestPyPI acceptance. Repository documentation/images linked from an index may require GitHub access while this repository is private.

## One-time TestPyPI account setup

Sign into your own [TestPyPI account](https://test.pypi.org/account/login/); it is separate from PyPI. Configure a [pending trusted publisher](https://test.pypi.org/manage/account/publishing/) with these exact settings:

| Field | Value |
| --- | --- |
| PyPI project name | `idlestop` |
| Owner | `MrMithun101` |
| Repository name | `idlestop` |
| Workflow name (filename) | `release.yml` |
| Environment name | `testpypi` |

The workflow filename is **not** `.github/workflows/release.yml`. Use your own account email if the form requests it. No API token or password belongs in GitHub secrets, chat, YAML or a command. If the project already exists under your account, add the same publisher through that project's Publishing settings instead. Name availability is not reserved until the first successful upload.

The repository's `testpypi` GitHub environment restricts deployments to `main`. Pending publishers become normal project publishers on their first successful upload. TestPyPI can prune projects/accounts; re-check registration if a later run is rejected.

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

Use a clean `dist/` containing only the intended version's wheel and source archive. Review `tar -tzf dist/idlestop-0.1.0.tar.gz` and `unzip -l dist/idlestop-0.1.0-py3-none-any.whl` before upload. The wheel contains runtime source, bundled scenarios/prices and license metadata. The source archive additionally includes tests, scripts and user-facing guides, but excludes internal build specifications, phase reports, decision logs, benchmark records and GitHub configuration. No runtime home, credentials, database or environment file belongs in either archive.

Check the four-version CI and rootless acceptance on the exact commit. The explicit release workflow independently runs lint, types, tests, core coverage, build and strict metadata checks, then uploads those artifacts in a separate OIDC-enabled job. No normal push, pull request or tag triggers publication. Only the publish job receives `id-token: write`; no permanent index credential is used. Immutable publisher-action revision is recorded in the workflow. Existing versions are not silently skipped or overwritten.

## TestPyPI publish

After registering the publisher and reviewing the distribution:

```sh
gh workflow run release.yml --ref main -f target=testpypi -f version=0.1.0
gh run list --workflow release.yml --limit 1
gh run watch RUN_ID --exit-status
```

Use the actual returned run ID in the last command. Successful upload is not fresh-install acceptance: run the isolated TestPyPI container check documented below. Record the source commit, release run, downloaded file hashes and actual result in the Phase Report. Do not upload a modified 0.1.0 after acceptance; index files cannot be replaced. A subsequent code change needs a new version.

## Fresh-container TestPyPI installation

TestPyPI does not contain a reliable copy of every dependency. Install declared runtime dependencies **separately from production PyPI**, then install the idlestop wheel from TestPyPI with `--no-deps --only-binary=:all:`. Do not combine indexes with `--extra-index-url`. The release acceptance script checks the downloaded artifact against the locally reviewed wheel before executing it, then exercises installed commands in an unprivileged container.

For the published 0.1.0 acceptance, use the original reviewed release checkout `12de1f5949384fbfed3fa72c78327cea43180269` and its clean 0.1.0 `dist/`. The current unpublished development checkout uses `PACKAGE_SOURCE=local`; its wheel must not be compared with the published 0.1.0 artifact. Build a minimal context containing only the reviewed wheel, its dependency list, the README and explicit acceptance fixtures:

```sh
python scripts/prepare_release_check.py dist /tmp/idlestop-release-context
docker build --build-arg PACKAGE_SOURCE=testpypi -f tests/integration/Release.Dockerfile -t idlestop-testpypi-check /tmp/idlestop-release-context
docker run --rm --network none --cap-drop ALL --security-opt no-new-privileges idlestop-testpypi-check
```

Choose a new context directory or remove only your previous generated context before repeating. Use `PACKAGE_SOURCE=local` before uploading to verify the built wheel with the same runtime checks. The explicit release workflow automatically performs both checks, with TestPyPI acceptance after publishing, and uploads the acceptance JSON plus SHA-256 manifest.

The container runs as UID 10001 from an ordinary wheel install, without the source checkout or editable import paths. The actual offline README demo must report $15.00 / $14.67 at its hypothetical $2/hour rate and create no runtime home. RunPod/AWS/Linux blocks run verbatim against **explicit synthetic GPU/provider prerequisites**, with normal config, real background daemon, SQLite, status/report and stop. The RunPod startup wrapper must preserve application arguments and refuse an enforcing config. External runtime networking and every provider action are forbidden. AWS's pip command finds its separately installed dependency without accessing an index.

Physical GPU/provider checks remain separate: synthetic prerequisites do not establish actual NVML compatibility, metadata/credentials, mount persistence, template services, phone delivery or cloud shutdown. Repeat the [GPU checklist](manual-gpu-check.md), [ntfy checklist](notifications.md) and [RunPod checklist](manual-runpod-check.md) in the intended environment.

## Production PyPI (later, explicit action)

Register a publisher on **pypi.org**, with the same owner/repository/workflow and environment **`pypi`**. Create a GitHub environment with that name and suitable deployment restrictions for your account plan. Confirm the live GPU/RunPod checklist, storage semantics, public documentation access and TestPyPI acceptance before choosing to release. Create the version's tag on the reviewed commit, then explicitly dispatch the workflow on that tag with `target=pypi` and matching `version`. The workflow rejects a production publish from a branch or a mismatched tag. This guide does not create that tag or dispatch production publication.

Sources checked 2026-12-06: [TestPyPI and dependency isolation](https://packaging.python.org/en/latest/guides/using-testpypi/), [creating a pending publisher](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/), [using trusted publishing](https://docs.pypi.org/trusted-publishers/using-a-publisher/), [official publishing action](https://github.com/pypa/gh-action-pypi-publish), [GitHub OIDC](https://docs.github.com/en/actions/reference/security/oidc), [private-repository environment availability](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments).
