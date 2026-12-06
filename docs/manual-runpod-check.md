# Manual RunPod acceptance — Phase 3

**Pending user-run acceptance.** The coding agent used mocked APIs, fake providers and harmless subprocesses. No real pod was stopped or terminated, and no actual phone delivery was claimed. This checklist is for a disposable RunPod pod you control, with no valuable workload and independent backups.

Stopping clears container disk. Put the checkout/venv, monitor state and checkpoint on verified persistent storage; `/workspace` is typical, but confirm the actual mount and SQLite/file-lock behavior. Retained storage still bills. Keep the RunPod console open to verify the target and recover it; a lost SSH session alone is not proof of stopping. Review [provider semantics](providers.md) first. Do not enable termination in this trial.

The following commands use **Bash**. Use a fresh home; never point a second monitor at your production state directory.

## Install and configure a dry run

From an authenticated checkout on the test pod (or clone the private repository with your normal GitHub authentication):

```sh
cd /workspace
git clone https://github.com/MrMithun101/idlestop.git
cd idlestop
python3 -m venv /workspace/idlestop-venv
source /workspace/idlestop-venv/bin/activate
python -m pip install .
export IDLESTOP_HOME=/workspace/.idlestop-phase3-check
```

If that checkout/home already exists, choose fresh test paths or deliberately reuse your own reviewed setup; init will not overwrite it. Confirm the pod ID in the RunPod console matches `RUNPOD_POD_ID`. Do not print environment dumps.

Subscribe to a private ntfy topic in the phone app. Set missing credentials without echoing them or putting values in command history:

```sh
if [ -z "${RUNPOD_API_KEY:-}" ]; then
  read -r -s -p 'RunPod API key (hidden): ' RUNPOD_API_KEY
  printf '\n'
  export RUNPOD_API_KEY
fi
read -r -s -p 'ntfy topic (hidden): ' IDLESTOP_NTFY_TOPIC
printf '\n'
export IDLESTOP_NTFY_TOPIC
idlestop init --provider runpod --ntfy-topic-env IDLESTOP_NTFY_TOPIC
```

Enter the actual **whole-pod USD/hour** price, or explicitly accept a matching sourced estimate. Leave the hook prompt blank for now. Check that the init test reaches your phone and includes an estimated rate. Config must contain environment-variable names only, never key/topic values. Missing or rejected pricing does not pass the dollar-estimate check.

Create a harmless checkpoint marker hook; this tests execution/persistence, not a real training checkpoint:

```sh
cat > /workspace/idlestop-phase3-checkpoint.py <<'PY'
from datetime import datetime, timezone
from pathlib import Path

Path('/workspace/idlestop-phase3-checkpoint.txt').write_text(
    datetime.now(timezone.utc).isoformat() + '\n'
)
PY
python - <<'PY'
from idlestop.config import Config, load_config, resolve_home
import yaml

home = resolve_home()
config = load_config(home)
config.enforce = False
config.action.mode = 'stop'
config.action.pre_stop_hook = (
    '/workspace/idlestop-venv/bin/python /workspace/idlestop-phase3-checkpoint.py'
)
config.detection.startup_grace = 60
config.detection.idle_window = 120
config.action.cancel_window = 120
config.notify.cooldown = 60
config = Config.model_validate(config.model_dump())
temporary = home / 'config.trial.tmp'
temporary.write_text(yaml.safe_dump(config.model_dump(mode='json'), sort_keys=False))
temporary.chmod(0o600)
temporary.replace(home / 'config.yaml')
PY
idlestop doctor --check-provider --test-notification
```

Confirm the expected visible GPU count, provider target and `provider_assigned_count_matches`, plus successful notification acceptance and phone delivery. Unavailable container PID details are acceptable only when surfaced and no required keep-alive check depends on them. Unknown utilization/inventory or a conflicting count is a failure; do not bypass it by copying a restricted container's visible UUIDs.

## Verify the provider NOOP

```sh
idlestop test-stop
test -f /workspace/idlestop-phase3-checkpoint.txt
idlestop report --all --json
```

The checker displays/skips the configured countdown by default and states that the real configured hook runs; optionally add `--wait-cancel-window` to exercise that wait too. Expect a NOOP warning on the phone, successful hook execution and `provider.stop(dry=True)`. The pod must remain running. NOOP must create no real action/savings record. RunPod's read-only check cannot prove stop permission; the later real disposable-pod trial is required for that. A failed notification, hook or inventory step is not a clean pass.

Optionally verify failure-abort in NOOP: temporarily replace the test hook with a harmless `exit 1`, confirm `test-stop` fails without a stop, then restore the marker hook above. Do not set `on_hook_failure: continue` for this acceptance trial.

## Verify cancellation before permitting a stop

Remove only the harmless marker created above, then start enforcement as a run override:

```sh
rm -f /workspace/idlestop-phase3-checkpoint.txt
idlestop start --enforce
idlestop status
```

Confirm **ENFORCING**, the correct local pod, mode `stop`, and verified assigned inventory. Do not use `--mock`. Leave all assigned GPUs unused. With the trial settings, expect a warning after roughly three minutes (one-minute grace/network warm-up plus two-minute qualification), followed by a two-minute cancel window. A GPU workload, download, keep-alive process or unknown reading must prevent action.

Immediately after the warning, while the countdown still has ample time:

```sh
idlestop cancel
idlestop pause 2h
idlestop status
```

Allow the next polling boundary to acknowledge both requests. Expect ACTIVE/paused, a cancellation event and phone message, no marker hook execution, and no provider request. Verify the pod remains running. Cancel cannot recall an already-dispatched request, so perform this test early in WARNING, not at zero. If anything differs, run `idlestop stop`, leave the pod running, and inspect logs before proceeding.

## Permit one disposable stop

When the target, backups and behavior above are confirmed, resume:

```sh
idlestop resume
idlestop status
```

Leave all GPUs unused. Resume requires a fresh two-minute qualification window, then the full two-minute warning window. Expect one warning for the new idle period, a stopping message, marker-hook creation and one real provider stop attempt. Minor additional preparation/delivery time follows the window. Keep the console open and verify the pod reaches its stopped/EXITED state. Record the provider console outcome independently of SSH disconnection or local `STOPPED` policy.

Notifications are best-effort: the stopping message gets a bounded delivery opportunity, but a final accepted message or acknowledgement record can be lost when the provider immediately stops its sender. A process killed before persisting acknowledgement leaves delivery unknown and produces no invented savings. Record which messages/records actually arrived.

After deliberately restarting the same test pod in the console, activate the persistent venv and inspect:

```sh
source /workspace/idlestop-venv/bin/activate
export IDLESTOP_HOME=/workspace/.idlestop-phase3-check
idlestop logs
idlestop report --all
idlestop report --all --json
```

Confirm the marker survived on the intended persistent mount. Restore defaults before any later monitor:

```sh
python - <<'PY'
from idlestop.config import Config, load_config, resolve_home
import yaml

home = resolve_home()
config = load_config(home)
config.enforce = False
config.action.mode = 'stop'
config.action.pre_stop_hook = None
config.detection.startup_grace = 1200
config.detection.idle_window = 1800
config.action.cancel_window = 600
config.notify.cooldown = 1800
config = Config.model_validate(config.model_dump())
temporary = home / 'config.restore.tmp'
temporary.write_text(yaml.safe_dump(config.model_dump(mode='json'), sort_keys=False))
temporary.chmod(0o600)
temporary.replace(home / 'config.yaml')
PY
```

Replace the marker hook only with your own reviewed checkpoint hook. Reestablish notification environment values in the new process before future monitoring. A later monitor start on the same target records that it is running and can reduce the earlier capped savings forecast; it does not establish the exact boot time or actual billing savings. Keep only one enforcing monitor per action target; home-directory locks do not coordinate different homes.

Record GPU/driver/backend, target/count match, source/rate, NOOP steps, cancellation/hook results, real console state, messages received and report totals. Share pass/fail notes without credentials, topics, webhook URLs, command output containing secrets, or environment dumps. Keep failed behavior paused/stopped and provide sanitized event reasons for debugging. Phase 4 is not authorized by completing this checklist.
