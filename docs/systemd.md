# Optional user-level systemd example

This example is for a Linux VM with an existing systemd **user manager**. RunPod and other containers do not need systemd: the normal background process and [startup wrapper](runpod-startup.md) remain supported. macOS uses mock development. No unit is installed by idlestop, and this guide does not enable enforcement.

## Install in a user-owned environment

From a checkout, install the current development package at the paths used by the [example unit](systemd/idlestop.service):

```sh
mkdir -p "$HOME/.local/share/idlestop" "$HOME/.local/state/idlestop"
python3 -m venv "$HOME/.local/share/idlestop/venv"
"$HOME/.local/share/idlestop/venv/bin/python" -m pip install .
"$HOME/.local/share/idlestop/venv/bin/idlestop" init --yes --provider none --home "$HOME/.local/state/idlestop"
mkdir -p "$HOME/.config/systemd/user"
cp docs/systemd/idlestop.service "$HOME/.config/systemd/user/idlestop.service"
```

Existing config is never overwritten. If initialization refuses because config already exists, inspect that config before proceeding. `provider: none` gives local-only dry-run monitoring; it cannot stop the VM. NVIDIA drivers/devices must be available for real sampling. Use the mock verification below when no GPU is available.

The executable paths start with `%h`, which systemd expands to the user's absolute home path. If your venv is elsewhere, change **both** executable paths and the state-home arguments to your actual absolute paths. This is not a shell command: systemd does not activate your shell's venv or expand `$HOME` in ExecStart. Keep secrets out of the unit; this example needs none.

## Verify, start and inspect

```sh
systemd-analyze --user verify "$HOME/.config/systemd/user/idlestop.service"
systemctl --user daemon-reload
systemctl --user start idlestop.service
systemctl --user status idlestop.service
journalctl --user -u idlestop.service -n 50
"$HOME/.local/share/idlestop/venv/bin/idlestop" status --home "$HOME/.local/state/idlestop"
```

`Type=simple` tracks the foreground monitor, so no forking service or systemd PIDFile directive is needed. idlestop still owns its normal pidfile/lock. The pre-start check refuses enforcing or terminate-mode config and emits a fixed error for malformed config rather than writing invalid field values into the journal. `Restart=on-failure` restarts unexpected failures after ten seconds; deliberate service stop does not restart it. Every monitor restart reapplies startup grace and requires fresh idle qualification.

For optional start when your user manager starts:

```sh
systemctl --user enable idlestop.service
```

This does not configure lingering or promise operation after logout. User-manager availability and lifetime depend on the VM's login setup; consult its administrator if you need a different lifetime. If `--user` reports no bus/runtime directory, do not install a system/root service as a workaround: use `idlestop start` normally, or arrange a user manager on that VM.

## Stop or remove the example

```sh
systemctl --user stop idlestop.service
systemctl --user disable idlestop.service
rm "$HOME/.config/systemd/user/idlestop.service"
systemctl --user daemon-reload
```

Stopping the service stops **monitoring**, never the VM. SIGTERM lets the daemon flush state and remove its pidfile; systemd's 30-second stop timeout bounds shutdown before forced cleanup. Reports/config remain in the state home. Use `systemctl --user stop` when systemd owns this process; use `idlestop stop` for independently launched monitors. Do not launch two monitors for one home.

This unit intentionally stays dry-run-only. Any later enforcing service needs a separately reviewed launch/config, [safety checks](safety.md), verified assigned GPUs and the [disposable RunPod checklist](manual-runpod-check.md). Do not remove the guard just to silence a failed start. Avoid service settings that hide GPUs, host processes or host network counters from sampling.

## Offline verification

With this checkout's package installed and `systemd-analyze` available:

```sh
python scripts/verify_systemd_example.py
```

The script adapts only executable/state paths into a temporary unit, validates it with the real user-scope analyzer, runs its pre-start guard, and starts/stops its foreground command with synthetic GPU telemetry. It also checks the persisted grace-reapplication event and zero initial qualification on both starts, plus guard refusal of enforcing config. Detector/scenario tests separately cover the actual grace window; initial live status can instead show network warm-up. It never installs/enables a service or calls a provider. CI records the analyzer version and user-bus availability. This proves syntax and process behavior; an actual VM's user-manager lifecycle remains an operator check.

Official references checked 2026-12-06: [service type/restart behavior](https://www.freedesktop.org/software/systemd/man/latest/systemd.service.html), [execution and environment](https://www.freedesktop.org/software/systemd/man/latest/systemd.exec.html), [user unit paths and specifiers](https://www.freedesktop.org/software/systemd/man/latest/systemd.unit.html), [analyzer verification](https://www.freedesktop.org/software/systemd/man/latest/systemd-analyze.html).
