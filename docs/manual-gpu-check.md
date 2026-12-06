# Phase 1 real-GPU checklist

This is the historical Phase 1/dev1 checklist. For current dry-run notification acceptance, use the [ntfy checklist](notifications.md); for approved Phase 3 enforcement, use the separate [RunPod checklist](manual-runpod-check.md). The restrictions below describe the historical dev1 build, not current Phase 3 capabilities.

Automated tests mock NVIDIA driver bindings. The coding agent has not validated a physical GPU. Run this checklist on your own Linux NVIDIA machine, RunPod pod, or suitable notebook shell. Every step is **dry run**; this version cannot run hooks, contact provider APIs, send notifications, or stop a machine.

From an authenticated clone of this private repository:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
idlestop init
idlestop doctor
```

On RunPod, set `export IDLESTOP_HOME=/workspace/.idlestop` before init, after checking the workspace storage configuration. The [official environment-variable reference](https://docs.runpod.io/pods/templates/environment-variables) documents `RUNPOD_POD_ID`; init only checks this local variable.

1. Confirm doctor finds the expected visible GPU count and identifies NVML or the SMI fallback. Compare the following driver output. The [official SMI reference](https://docs.nvidia.com/deploy/nvidia-smi/index.html#selective-query-options) documents CSV flags; exact field availability still needs this hardware check.

   ```sh
   nvidia-smi --query-gpu=index,uuid,name,utilization.gpu,utilization.memory,memory.used,memory.total,power.draw --format=csv,noheader,nounits
   ```

2. Unsupported utilization must remain unknown, never idle zero. Unsupported optional power can be absent. In containers, inaccessible host PIDs must not crash collection; doctor should explain process visibility limits. Visible GPUs do not prove full physical-host coverage.
3. For a quick test, edit config to use `startup_grace: 1m`, `idle_window: 2m`, `sample_interval: 10s` under detection, and keep `enforce: false`. Start monitoring:

   ```sh
   idlestop start
   idlestop status
   idlestop logs --follow
   ```

4. Leave GPUs unused for about three minutes: one minute of grace/network warm-up plus two minutes to qualify. Expect one ACTIVE → IDLE event and no machine action. Start an existing training/inference workload and confirm ACTIVE returns at the next observed activity. After the job stops, a fresh full window must be required.
5. On multiple GPUs, work on any one GPU must keep the machine ACTIVE. Test a configured process keep-alive; if its process list cannot be inspected, qualification must stay unknown/active.
6. In another shell with the same home, exercise controls:

   ```sh
   idlestop pause 2h
   idlestop status --json
   idlestop resume
   idlestop stop
   idlestop status
   ```

7. Controls say queued and should be acknowledged on the next sample. Confirm the persisted pause deadline. A second start must refuse. After stop, status exits 1, the pidfile is gone, summaries are flushed, and the machine is still running.
8. Restart and confirm startup grace reapplies and an unexpired pause persists. Foreground SIGINT/SIGTERM must also flush state and remove the pidfile. Restore default 20-minute grace and 30-minute idle window after testing.

Record GPU model/count, driver version, backend, container visibility, and pass/fail notes. Do not include environment dumps, tokens, webhook URLs, or private training command lines.
