# Manual Vast.ai acceptance — Phase 8

**Pending user-run acceptance.** Automated checks use synthetic credentials and intercepted HTTP. No real Vast instance was stopped/destroyed, no storage persistence or billing outcome was established, and no phone delivery was claimed. Use a disposable **Docker instance you control**, with no valuable workload and independent backups. Keep the Vast console open throughout. This checklist permits one deliberate stop; it never tests termination.

Read [Vast provider behavior](providers.md#vastai), [safety](safety.md) and the official [instance lifecycle](https://docs.vast.ai/guides/instances/manage-instances). Stop preserves instance data but storage still bills; stopped instances release GPU reservation, so restarting depends on availability. Destroy permanently deletes data. Do not use an OS shutdown as a substitute for the API. A lost SSH session or local `STOPPED` state is insufficient proof.

## Prepare a private dry run

These commands use **Bash** inside the disposable instance. Start from an authenticated, reviewed Phase 8 checkout; the private repository needs your normal GitHub access. The published TestPyPI 0.1.0 package has no Vast adapter. Choose a writable path whose instance-storage persistence and SQLite/file-lock support you have independently verified; there is no assumed `/workspace` mount.

```sh
read -r -p 'Absolute path on verified persistent instance storage: ' trial_storage
case "$trial_storage" in /*) ;; *) printf 'Absolute path required\n'; exit 1;; esac
export IDLESTOP_TRIAL_ROOT
IDLESTOP_TRIAL_ROOT=$(mktemp -d "$trial_storage/idlestop-phase8.XXXXXX") || exit 1
python3 -m venv "$IDLESTOP_TRIAL_ROOT/venv"
source "$IDLESTOP_TRIAL_ROOT/venv/bin/activate"
python -m pip install .
idlestop --version
export IDLESTOP_HOME="$IDLESTOP_TRIAL_ROOT/state"
```

For the current audited checkout, expect `0.1.1.dev9`; the historical Phase 8 checkout reports `0.1.1.dev8`. Independently match the local `CONTAINER_ID` to the console instance ID, GPU assignment and disposable workload. Do not replace it with another instance's ID. The documented runtime normally supplies `CONTAINER_API_KEY`; ensure the monitor's shell inherits it without printing/copying its value. Explicit Vast selection below does not need a label; auto detection needs both numeric ID and `VAST_CONTAINERLABEL`. Missing variables require targeted setup from a trusted source, not an environment dump or account-wide key fallback.

```sh
test -n "${CONTAINER_ID:-}" || { printf 'Local identity missing\n'; exit 1; }
test -n "${CONTAINER_API_KEY:-}" || { printf 'Per-instance credential missing\n'; exit 1; }
read -r -s -p 'Private ntfy topic (hidden): ' IDLESTOP_NTFY_TOPIC
printf '\n'
export IDLESTOP_NTFY_TOPIC
idlestop init --provider vast --ntfy-topic-env IDLESTOP_NTFY_TOPIC
```

Subscribe to that topic on your phone first. Enter the actual **whole-instance USD/hour** compute rate in init; marketplace rates are dynamic and no bundled Vast rate is inferred. Leave the hook prompt blank initially. Confirm receipt of the notification and rate. YAML must contain environment-variable names only. Missing/unpriced data cannot pass the dollar-estimate check. Review storage/network charges separately from the compute estimate.

## Configure a harmless checkpoint and short trial windows

```sh
cat > "$IDLESTOP_TRIAL_ROOT/checkpoint.py" <<'PY'
import os
from datetime import datetime, timezone
from pathlib import Path

root = Path(os.environ['IDLESTOP_TRIAL_ROOT'])
(root / 'checkpoint.txt').write_text(datetime.now(timezone.utc).isoformat() + '\n')
PY
python - <<'PY'
import os
import shlex
import sys
from pathlib import Path
from idlestop.config import Config, load_config, resolve_home
import yaml

root = Path(os.environ['IDLESTOP_TRIAL_ROOT'])
home = resolve_home()
config = load_config(home)
config.enforce = False
config.action.mode = 'stop'
config.action.on_hook_failure = 'abort'
config.action.pre_stop_hook = shlex.join([sys.executable, str(root / 'checkpoint.py')])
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

Require the correct local target, actual visible GPU count and `provider_assigned_count_matches`, readable utilization, verified price and successful phone delivery. `num_gpus` is the independent assignment; local `GPU_COUNT` is not a substitute. If assignment is missing, stop here until you independently establish **all** assigned physical GPU UUIDs and deliberately configure the full UUID list. A conflicting count, unknown state/telemetry, denied credentials or required keep-alive visibility failure is a failed prerequisite. Do not weaken safeguards to pass the trial. Current read checks conservatively require all four returned lifecycle fields to be `running`; unfamiliar provider states need investigation.

## Exercise NOOP and hook failure

```sh
idlestop test-stop
test -f "$IDLESTOP_TRIAL_ROOT/checkpoint.txt"
idlestop report --all --json
```

Expect a NOOP warning, the real harmless marker hook, skipped countdown and successful `provider.stop(dry=True)`. Only GET requests are used. The instance stays running, with no real action/savings record. GET success proves read access, **not** stop/destroy permission. A failed hook/notification/inventory step is not a clean pass. Optionally temporarily set the hook to harmless `exit 1`: NOOP should fail, with the instance still running. Restore the marker hook and leave failure policy `abort`. Never use a valuable training hook for this trial.

## Prove cancellation before permitting a stop

```sh
rm -f "$IDLESTOP_TRIAL_ROOT/checkpoint.txt"
idlestop start --enforce
idlestop status
```

Require ENFORCING, the correct local Vast target and mode `stop`. Do not pass `--mock`; synthetic telemetry cannot authorize an action. Keep only one enforcing monitor per instance: locks coordinate one home, not multiple homes. Leave **all assigned GPUs** unused. Expect warning after roughly three minutes (grace/warm-up plus qualification), then a full two-minute cancellation window. Activity, network keep-alive or unknown data must prevent action.

While ample WARNING time remains:

```sh
idlestop cancel
idlestop pause 2h
idlestop status
```

Wait for the polling boundary. Require ACTIVE/paused, cancellation logs/message, no marker and a still-running instance in the console. Cancellation cannot recall an already dispatched request. If any result differs, run `idlestop stop` to stop monitoring and investigate before resuming.

## Permit one disposable stop and verify independently

```sh
idlestop resume
idlestop status
```

Leave the instance unused. Resume requires fresh qualification and the full warning window, then the checkpoint hook, fresh provider/inventory/telemetry/control checks and one stop request. Independently verify the correct instance reaches stopped state in the Vast console; record the time, retained storage charges and compute billing outcome. Do not infer these from SSH loss or a notification.

A timeout triggers a fresh GET before a bounded retry. An observed desired `stopped` state after this monitor's own attempt prevents duplicate PUT and records acceptance **without claiming shutdown**. At most three attempts are permitted; there is no destroy fallback. If the instance stops its sender before acknowledgement is saved, local delivery remains unknown and savings may be absent. Notifications are best-effort; record which messages actually arrived.

Restart the **same** instance deliberately in the console when GPUs are available. Reestablish the verified trial root and credential/topic variables in the new shell, without writing secret values to files or history:

```sh
# Set this to the exact trial root recorded before stopping; never another production home.
read -r -p 'Exact prior trial root: ' IDLESTOP_TRIAL_ROOT
export IDLESTOP_TRIAL_ROOT
source "$IDLESTOP_TRIAL_ROOT/venv/bin/activate"
export IDLESTOP_HOME="$IDLESTOP_TRIAL_ROOT/state"
test -f "$IDLESTOP_TRIAL_ROOT/checkpoint.txt"
idlestop logs
idlestop report --all
idlestop report --all --json
```

Require retained marker/state and consistent historical rate. Accepted requests carry the approved 12-hour capped forecast until a later observed monitor restart can reduce it; the forecast is attributed to acceptance date. It is not an invoice or proof all charges stopped. If startup automation exists, ensure it cannot silently relaunch an enforcing monitor during recovery.

Restore safe defaults before any later monitor:

```sh
python - <<'PY'
from idlestop.config import Config, load_config, resolve_home
import yaml

home = resolve_home()
config = load_config(home)
config.enforce = False
config.action.mode = 'stop'
config.action.pre_stop_hook = None
config.action.on_hook_failure = 'abort'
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

Record version/commit, GPU/driver/backend, target/count match, rate/source, NOOP/hook/cancel outcomes, actual console state, restart/persistence, messages received and reported estimate. Share sanitized pass/fail notes only, without credentials, topic, raw API bodies, environment dumps or secret-bearing hook output. Live acceptance remains pending until these observations exist. Completing this checklist does not authorize Phase 9 or publishing.
