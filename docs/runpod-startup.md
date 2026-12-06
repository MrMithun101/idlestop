# Start a dry-run monitor alongside a RunPod application

Install idlestop in your image or active environment first; use the [current TestPyPI instructions](../README.md#install-and-try-it) until production publication. Keep the install separate from startup so restarting a pod does not depend on package-index availability. Use an unprivileged account and a writable persistent mount with working SQLite/file locks. No sudo or systemd is needed.

The checked-in [scripts/runpod-start.sh](../scripts/runpod-start.sh) is a **dry-run-only** example. Put it at `/app/runpod-start.sh` in your image, then set the startup command to your wrapper plus your actual long-running application, for example:

```sh
/app/runpod-start.sh python /app/train.py
```

That path is an example application you supply, not a file shipped by idlestop. The wrapper defaults `IDLESTOP_HOME` to `/workspace/.idlestop`, creates a dry-run RunPod config only if missing, validates that an existing config is still dry-run stop mode, starts monitoring in the background, then uses `exec` to preserve your application as the main process. It refuses an enforcing/terminate config or an already-running monitor instead of silently overriding it. Startup errors stop the wrapper; inspect them before retrying. There is no automatic installation, secret injection, hook execution or enforcement.

Equivalent startup-command pattern after installation:

```sh
export IDLESTOP_HOME=/workspace/.idlestop
idlestop init --yes --provider runpod  # first setup only; omit when config already exists
idlestop start
exec python /app/train.py
```

The block's application must remain running to keep the container useful. Do not use `idlestop start` alone as a replacement for the container's main command: it backgrounds monitoring and exits. `start --foreground` is suitable when monitoring itself is intentionally the main process, but it does not also start your training/Jupyter service.

## Template behavior and storage

RunPod's [custom-template guide, startup section](https://docs.runpod.io/pods/templates/create-custom-template#step-4-configure-container-startup-behavior) documents default base services, launching an application alongside them, and replacing the entrypoint to run only an application. **Replacing your template's entrypoint can remove its Jupyter/SSH setup.** Integrate the wrapper into your existing startup script, or use your template's documented service-start mechanism before calling it. Do not assume all images have `/start.sh` or the same entrypoint/CMD semantics. The wrapper itself does not launch Jupyter or SSH.

The [environment-variable reference](https://docs.runpod.io/pods/templates/environment-variables) documents `RUNPOD_POD_ID` and provider credentials. Inject any key/topic through the platform's secret environment setup; do not put it in a Dockerfile, startup command, YAML or shell history. The wrapper configures no notification channel and makes no provider mutation. Configure and test notifications separately in the [notification guide](notifications.md).

Verify [pod storage semantics](https://docs.runpod.io/pods/storage/types): container disk can disappear on stop, while persistent volumes may survive and remain billable. Keep checkpoints and state on storage you have verified. A persistent home keeps reports and pause state, but a monitor restart always reapplies startup grace. Before enabling enforcement through a separately reviewed launch command, complete the [disposable-pod checklist](manual-runpod-check.md) and configure a safe checkpoint hook. The startup example never enables it.

Sources checked 2026-12-06. Automated wrapper/quickstart verification uses synthetic GPU and provider fixtures; actual template services, mount persistence, credentials and real GPU behavior remain user-run checks.
