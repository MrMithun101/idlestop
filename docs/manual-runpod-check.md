# Disposable RunPod acceptance — 0.1.2b1 supervised beta

**Pending owner-run Phase 12 acceptance.** The coding agent used mocked APIs, fake providers and harmless subprocesses. No real pod was stopped or terminated, and no actual phone delivery was claimed. This checklist is for a disposable RunPod pod you control, with no valuable workload and independent backups.

Stopping clears container disk. Put the checkout/venv, monitor state and checkpoint on verified persistent storage; `/workspace` is typical, but confirm the actual mount and SQLite/file-lock behavior. Retained storage still bills. Keep the RunPod console open to verify the target and recover it; a lost SSH session alone is not proof of stopping. Review [provider semantics](providers.md) first. Do not enable termination in this trial.

The following commands use **Bash**. Use a fresh home; never point a second monitor at your production state directory.

## Install and configure a dry run

Use the reviewed **0.1.2b1** wheel containing the Phase 11 recovery fixes. Keep the console open, disable any startup supervisor that could relaunch an enforcing monitor, and confirm this is the disposable pod with no valuable workload. Verify `/workspace` is the intended **local persistent volume disk**, not an unverified network/global mount, and has sufficient space. If your persistent path differs, adapt every path consistently before starting. This trial does not provision/delete pods or test termination.

Create a fresh environment and download directory:

```sh
cd /workspace
python3 -m venv /workspace/idlestop-beta-0.1.2b1-venv
source /workspace/idlestop-beta-0.1.2b1-venv/bin/activate
mkdir /workspace/idlestop-beta-0.1.2b1-download
python -m pip download --index-url https://test.pypi.org/simple/ --no-deps --only-binary=:all: --dest /workspace/idlestop-beta-0.1.2b1-download idlestop==0.1.2b1
python -m pip hash /workspace/idlestop-beta-0.1.2b1-download/idlestop-0.1.2b1-py3-none-any.whl
```

**Compare that SHA-256 with the supervisor's reviewed artifact record before installing.** If it differs, stop. Install dependencies from PyPI and that same verified local wheel, without a second index download:

```sh
python -m pip install 'nvidia-ml-py>=12.535.133,<14' 'typer>=0.15,<0.20' 'click>=8.1,<8.2' 'rich>=13.9,<15' 'PyYAML>=6.0.2,<7' 'pydantic>=2.9,<2.12' 'httpx>=0.27,<0.29' 'anyio>=4,<4.13'
python -m pip install --no-deps /workspace/idlestop-beta-0.1.2b1-download/idlestop-0.1.2b1-py3-none-any.whl
export IDLESTOP_HOME=/workspace/.idlestop-beta-runpod-0.1.2b1
idlestop --version
```

Expect exactly `0.1.2b1`. If a path already exists, choose fresh paths or deliberately review your own prior setup; init refuses to overwrite config. Record the wheel hash, source revision, public template/image name/digest, Python/OS, GPU model/count, driver, mount type and actual whole-pod rate in [the evidence record](beta-results.md). Do not print environment dumps or share the actual pod ID/credentials. Privately confirm console identity matches `RUNPOD_POD_ID`.

Compare NVIDIA readings before and during real training, inference, downloads and idle periods:

```sh
nvidia-smi --query-gpu=index,uuid,name,driver_version,utilization.gpu,utilization.memory,memory.used,memory.total --format=csv,nounits
```

Record timestamps and comparable trends; snapshots can be sampled at different moments. Unknown/unsupported fields are not idle zero. Container PID limitations must be surfaced. A busy peer GPU protects the whole pod. The [NVIDIA reference](https://docs.nvidia.com/deploy/nvidia-smi/index.html#selective-query-options) documents selective CSV queries; actual driver field availability is part of this check.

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
cat > /workspace/idlestop-beta-0.1.2b1-checkpoint.py <<'PY'
from datetime import datetime, timezone
from pathlib import Path

Path('/workspace/idlestop-beta-0.1.2b1-checkpoint.txt').write_text(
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
    '/workspace/idlestop-beta-0.1.2b1-venv/bin/python /workspace/idlestop-beta-0.1.2b1-checkpoint.py'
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
test -f /workspace/idlestop-beta-0.1.2b1-checkpoint.txt
idlestop report --all --json
```

The checker displays/skips the configured countdown by default and states that the real configured hook runs; optionally add `--wait-cancel-window` to exercise that wait too. Expect a NOOP warning on the phone, successful hook execution and `provider.stop(dry=True)`. The pod must remain running. NOOP must create no real action/savings record. RunPod's read-only check cannot prove stop permission; the later real disposable-pod trial is required for that. A failed notification, hook or inventory step is not a clean pass.

Optionally verify failure-abort in NOOP: temporarily replace the test hook with a harmless `exit 1`, confirm `test-stop` fails without a stop, then restore the marker hook above. Do not set `on_hook_failure: continue` for this acceptance trial.

## Verify cancellation before permitting a stop

Remove only the harmless marker created above, then start enforcement as a run override:

```sh
rm -f /workspace/idlestop-beta-0.1.2b1-checkpoint.txt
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

## Require a real hook-failure abort

After the earlier cancellation/pause is acknowledged, stop monitoring, switch only the harmless hook to a failing command, and explicitly require abort behavior:

```sh
idlestop stop
python - <<'PYCODE'
from idlestop.config import Config, load_config, resolve_home
import yaml
home = resolve_home()
config = load_config(home)
config.enforce = False
config.action.pre_stop_hook = 'exit 37'
config.action.on_hook_failure = 'abort'
config = Config.model_validate(config.model_dump())
temporary = home / 'config.hook-failure.tmp'
temporary.write_text(yaml.safe_dump(config.model_dump(mode='json'), sort_keys=False))
temporary.chmod(0o600)
temporary.replace(home / 'config.yaml')
PYCODE
idlestop start --enforce
idlestop resume
```

Attend the entire warning window. Expect `Safety hook failed; stop aborted`, an error notification, no checkpoint marker and **no provider dispatch**. Independently confirm the same pod stays RUNNING in the console, then run `idlestop stop` to end the monitor before another qualification. A NOOP hook failure alone is not this acceptance result. If anything is unclear, stop here and return sanitized observations.

Restore the successful marker hook while the monitor is stopped:

```sh
python - <<'PYCODE'
from idlestop.config import Config, load_config, resolve_home
import yaml
home = resolve_home()
config = load_config(home)
config.enforce = False
config.action.on_hook_failure = 'abort'
config.action.pre_stop_hook = '/workspace/idlestop-beta-0.1.2b1-venv/bin/python /workspace/idlestop-beta-0.1.2b1-checkpoint.py'
config = Config.model_validate(config.model_dump())
temporary = home / 'config.hook-success.tmp'
temporary.write_text(yaml.safe_dump(config.model_dump(mode='json'), sort_keys=False))
temporary.chmod(0o600)
temporary.replace(home / 'config.yaml')
PYCODE
```

## Permit one disposable stop

When target identity, persistent backups, controls and hook-failure behavior are confirmed, start a new enforcing monitor as an explicit run override:

```sh
idlestop start --enforce
idlestop status
```

Leave all GPUs unused. This new monitor reapplies one-minute grace/network warm-up, then requires fresh two-minute qualification and the full two-minute warning window. Expect one warning for the new idle period, a stopping message, marker-hook creation and one real provider stop attempt. Minor additional preparation/delivery time follows the window. Keep the console open and verify the pod reaches its stopped/EXITED state. Record the provider console outcome independently of SSH disconnection or local `STOPPED` policy.

Notifications are best-effort: the stopping message gets a bounded delivery opportunity, but a final accepted message or acknowledgement record can be lost when the provider immediately stops its sender. A process killed before persisting acknowledgement leaves delivery unknown and produces no invented savings. Record which messages/records actually arrived.

After deliberately restarting the same test pod in the console, activate the persistent venv and inspect:

```sh
source /workspace/idlestop-beta-0.1.2b1-venv/bin/activate
export IDLESTOP_HOME=/workspace/.idlestop-beta-runpod-0.1.2b1
idlestop logs
idlestop report --all
idlestop report --all --json
```

Confirm the marker and intended history survived on the recorded mount. Recheck assigned/visible GPUs before later monitoring: restart can fail or return without the expected GPUs when capacity changed. Do not infer GPU availability from persistence alone. Restore defaults before any later monitor:

```sh
python - <<'PY'
from idlestop.config import Config, load_config, resolve_home
import yaml

home = resolve_home()
config = load_config(home)
config.enforce = False
config.action.mode = 'stop'
config.provider = 'none'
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

For the longer normal-default trial, keep enforcement off and provider `none`. Use [the beta workload observations](beta-guide.md#use-normal-workloads-and-normal-defaults) with real training, inference gaps, downloads, configured keep-alives and idle time. Start monitoring with `idlestop start`, attend the session, record duration/readings/controls/phone/report behavior, and finish with `idlestop stop`. The shortened sequence does not replace this normal-default evidence.

Replace the marker hook only with your own reviewed checkpoint hook in a separately reviewed future enforcing setup. Reestablish notification environment values in the new process before future monitoring. A later monitor start on the same target records that it is running and can reduce the earlier capped savings forecast; it does not establish the exact boot time or actual billing savings. Keep only one enforcing monitor per action target; home-directory locks do not coordinate different homes.

Record GPU/driver/backend, target/count match, source/rate, NOOP steps, cancellation/hook results, real console state, messages received and report totals. Share pass/fail notes without credentials, topics, webhook URLs, command output containing secrets, or environment dumps. Keep failed behavior paused/stopped and provide sanitized event reasons for debugging. Populate [the Phase 12 evidence record](beta-results.md) with observed results and leave untested checks not run. Broader release and other providers are not established by this one setup.

Official RunPod lifecycle and storage contracts rechecked 2026-12-07: [manage pods](https://docs.runpod.io/pods/manage-pods), [storage types](https://docs.runpod.io/pods/storage/types). The stop releases compute while retained volume storage remains billable; restart GPU availability must be independently checked.
