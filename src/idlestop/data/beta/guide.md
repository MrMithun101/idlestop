# Supervised dry-run beta — 0.1.2b1

**This is a supervised learning trial, not a broad release or a live-tested provider claim.** This candidate includes the Phase 11 recovery fixes; TestPyPI 0.1.1 does not. GitHub remains private. The package includes this guide, the RunPod checklist, recovery/troubleshooting material and a feedback form in a self-contained HTML manual. No repository login is needed to read the installed manual.

RunPod is the first live-validation target. **Actual GPU readings, phone delivery, stop/restart/persistence and independent-user feedback are pending.** AWS, GCP and Vast adapters have automated/mocked acceptance only. A completed shortened RunPod sequence will not by itself validate normal workloads or other templates/providers.

## Get the exact candidate and manual

Use the [README's two-stage TestPyPI install](index.html#doc-readme-md--install-and-try-it), pinned to **0.1.2b1**, in a new virtual environment. Dependencies come from PyPI; idlestop alone comes from TestPyPI with `--no-deps`. Do not combine indexes. Check `idlestop --version` before every evidence run. Your supervisor should give you the reviewed wheel SHA-256 and source revision, or the checked offline bundle. A new candidate after fixes needs a new version and another review; do not silently use moving `main`.

To find the installed HTML manual:

```sh
python -c 'from importlib.resources import files; print(files("idlestop").joinpath("data/beta/index.html"))'
```

On a remote GPU, print the included Markdown guide or copy the HTML file to your own computer. To read the manual **without installing** idlestop, download the pinned public wheel onto your own computer and extract it into a fresh directory:

```sh
python -m pip download --index-url https://test.pypi.org/simple/ --no-deps --only-binary=:all: idlestop==0.1.2b1
python -m zipfile -e idlestop-0.1.2b1-py3-none-any.whl idlestop-0.1.2b1-guide
```

Open `idlestop-0.1.2b1-guide/idlestop/data/beta/index.html` in a browser. The HTML has no scripts, remote images or external style/font dependencies. Official-source links work when you deliberately open them; private GitHub links still require access. The manual supplies the beta's operational guides internally. Its repository-only notice covers optional source/internal records outside those guides.

The supervisor's offline ZIP includes the same wheel/source archive, manual, runtime requirements, checksums and a local verifier. Unpack it into a fresh directory, compare the ZIP hash with the supervisor's separately supplied value, and run `python verify_bundle.py`. Then install requirements from PyPI and the verified local wheel with `--no-deps`. The verifier detects changed files; it does not authenticate a manifest rewritten by the same person who changed them.

## Start in monitoring-only mode

Use a Linux NVIDIA machine you control, with a fresh user-owned home and working local SQLite/file locks. On RunPod, verify the real persistent volume and mount type; `/workspace` by itself does not establish storage semantics. Use your normal workload environment and a separate virtual environment for idlestop; no root, systemd or provider API key is needed for this dry-run beta.

```sh
export IDLESTOP_HOME=/absolute/verified/persistent/path/.idlestop-beta-monitor
idlestop init --provider none
idlestop doctor
idlestop start
idlestop status --json
```

Enter the actual **whole-machine USD/hour**, leave notification/hook prompts blank initially, and confirm **DRY RUN**, provider `none`, mode `stop`. If the fresh home already exists, choose a new path; do not overwrite someone else's config. This monitor-only setup cannot request provider shutdown. Do not use `--mock` for real evidence. `demo` is an offline illustration, not hardware validation.

If GPU readings or required inventory/visibility checks are unknown, record the problem instead of treating missing data as zero. Compare timestamps and trends with NVIDIA's tools; snapshot timings can differ. Report inaccessible container PIDs rather than guessing an owner. Keep only one monitor per chosen home and one enforcing monitor per action target.

## Use normal workloads and normal defaults

Keep ten-second sampling, twenty-minute grace, thirty-minute idle qualification and the normal ten-minute cancellation configuration. The initial all-idle warning normally needs about fifty minutes with defaults. The qualification window's rental cost and report's qualified-idle waste are different quantities. Observe your existing representative training, inference, downloads and idle gaps; do not create an expensive new workload just to finish a checklist.

- **Training:** compare observed GPU/memory-controller utilization with `nvidia-smi`; note evaluation/checkpoint gaps and whether a later idle finding fits what you were doing.
- **Inference:** include realistic request gaps and small bursts. If legitimate interactive use is called idle, record it as unexpected rather than changing thresholds to make a result pass.
- **Downloads:** record the observed network rate and duration. The default keep-alive uses a sixty-second rx+tx average of at least 5 MB/s; slower downloads do not establish that keep-alive. Do not expose private dataset URLs.
- **Configured keep-alives:** test a harmless recognizable process using the existing [configuration guidance](index.html#doc-docs-usage-md). Required process visibility must be available or qualification must remain unknown. Record whether that container can inspect the relevant process.
- **Idle:** leave the assigned GPUs unused after grace and observe one dry-run idle transition. A busy peer GPU should protect a multi-GPU machine. Record the actual GPU count/visibility; do not infer unseen devices.

Exercise `idlestop pause 2h`, `idlestop resume`, `idlestop status --json`, `idlestop report --all --json` and `idlestop stop`. Controls acknowledge at a later polling boundary. Stopping the monitor leaves the machine running; close out your rental yourself using your normal provider process. Do not leave an idle rental running unattended for this beta.

Optional phone testing uses [the notification guide](index.html#doc-docs-notifications-md) and a topic stored in an environment variable. Endpoint acceptance is not phone delivery: record that you actually saw the push. Updating secrets in another shell does not update a running monitor; restart it deliberately. Share no topics, keys or environment dumps.

## Supervised stopping is a separate trial

Independent testers stay in dry run. Only the owner/supervisor's **disposable RunPod** trial uses enforcement, following [the complete pinned checklist](index.html#doc-docs-manual-runpod-check-md). It separately proves early cancellation, pause, real hook failure abort, marker-hook success, one actual stop, console verification and restart/persistence. It then restores defaults and runs representative workloads. A lost SSH session, local `STOPPED`, API acceptance or a passed NOOP is not proof of shutdown or ended billing.

## Report what happened

Use [the feedback form](index.html#doc-docs-beta-feedback-md). Record installation friction, unexpected idle classifications, warning usefulness, cost clarity, trust concerns and whether existing scripts already solve your problem. Use an anonymous tester code; disclose no identity unless you choose to. The supervisor will maintain [the evidence record](index.html#doc-docs-beta-results-md) and distinguish not-run, failed and observed passes.

Send sanitized feedback through the same channel in which the supervisor invited you. GitHub issues are private; you do not need a GitHub account to participate via that channel. No telemetry, feedback collection service, automatic upload or contact discovery is built into idlestop.

For failures, stop monitoring if necessary, preserve your state, and use [the backup/recovery guide](index.html#doc-docs-upgrading-md). Do not rerun init over history or use `test-stop` for debugging without reviewing its real hook. Include a short sanitized categorical error, package version and environment; omit raw config, command lines, API bodies and secret-bearing logs.
