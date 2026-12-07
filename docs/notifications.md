# Notification setup and real-GPU ntfy acceptance — Phase 3

The coding agent used **mocked HTTP only**, as requested. Actual GPU detection plus phone delivery remains a user-run acceptance check. HTTP 2xx/Slack `ok` means an endpoint accepted a message; it does not prove a phone displayed a push.

The original dry-run checklist below remains useful; the separate [Phase 3 RunPod checklist](manual-runpod-check.md) covers provider NOOP, the real hook, cancellation and one disposable enforcement stop.

## Configure only environment-variable names

Set the real secret value in your shell or secret manager, then reference its environment-variable name:

```sh
idlestop init --ntfy-topic-env IDLESTOP_NTFY_TOPIC
idlestop init --slack-webhook-env IDLESTOP_SLACK_WEBHOOK
idlestop init --discord-webhook-env IDLESTOP_DISCORD_WEBHOOK
```

These are alternative fresh-config examples; do not run all three against the same existing home. Multiple flags can configure multiple channels in one invocation. Interactive init also lets you choose a channel and enter its environment-variable name. `init` saves the config before testing. If a test fails, the config remains available for correction; rerunning init refuses to overwrite it or send another test.

For an existing configured home:

```sh
idlestop doctor --test-notification
```

Normal `doctor`, `report`, `status`, and the accelerated `demo` do not send notifications. Dry-run `start`, including real-time `start --mock`, uses explicitly configured channels when `notify_in_dry_run: true`. With no channels configured or with that flag false, dry-run monitoring sends nothing. Enforcement uses configured channels regardless of the dry-run flag. Environment changes in another shell do not change a running daemon's inherited environment; restart it after updating secrets.

- Slack uses the incoming webhook URL from the [official setup guide](https://docs.slack.dev/messaging/sending-messages-using-incoming-webhooks/), referenced by `slack_webhook_env`.
- Discord uses an incoming webhook URL, `content`, `wait=true`, and disabled mentions per the [execute-webhook contract](https://docs.discord.com/developers/resources/webhook#execute-webhook). Existing thread query parameters are preserved.
- ntfy POSTs UTF-8 text to the selected topic per the [publishing API](https://docs.ntfy.sh/publish/). Topics are password-like names of up to 64 letters, numbers, dashes, or underscores; choose an unguessable name per the [topic guidance](https://docs.ntfy.sh/publish/#picking-a-topic). This phase supports basic topic publishing, not authenticated ntfy account/token setup.

HTTPS is required. A non-secret `ntfy_base_url` supports self-hosted HTTPS (including a path prefix); explicit loopback HTTP is allowed for local development. User-info, queries, and fragments in the base URL are rejected. Slack/Discord hosts are validated. Notification sends use no redirects, ambient proxies, metadata discovery, retries, or secondary network destinations.

## What messages mean

A dry-run notification leads with the estimated whole-machine USD/hour rate. It separately labels the observation window's rental cost and qualified-idle waste, then explains warning/cancellation before any future stop. At the first qualifying sample, qualified-idle waste is zero; the qualification window already had a rental cost. Unknown prices show time and a prompt to set a rate, with no guessed dollar amount.

A single bounded worker keeps HTTP out of the sampling loop. At most three messages are queued. Cooldowns are per channel **and message kind**, and persist across restarts, so a warning does not suppress its cancellation or stopping message. There is at most one **attempt** per channel/kind/idle period, including failures. A failed or uncertain request is not automatically retried because it might already have posted. A new dry-run period can notify after cooldown expires; if still in cooldown at entry, it can notify later while that period remains IDLE.

Enforcement sends warning/cancelled/stopping/accepted/error messages as applicable. The dry-run opt-out flag does not disable enforce warnings, and explicit init/doctor/test-stop tests still send selected channels. Every transition logs locally; remote success is not required for enforcement under the approved policy. Before dispatch, a stopping notice gets up to ten seconds to finish an attempt while fresh samples and controls continue. A final accepted message can be lost if the provider immediately shuts down its sender. Neither endpoint acceptance nor local `STOPPED` establishes actual phone delivery or billing savings.

Failures log only channel and categorical outcome (`timeout`, `body_read_timeout`, `http_status_429`, etc.), never endpoint values, response bodies, or exception strings. HTTPX/HTTPCore wire logs are suppressed only within notification sends. Shutdown waits at most one second for the worker; interrupted sends are recorded with unknown delivery and not retried. Configured notifications are best-effort and never crash monitoring.

Slack acknowledgement validation has a three-second elapsed body-reading budget and 4096-byte cap, alongside the existing three-second HTTPX inactivity timeout. A trickling body or slow final EOF fails validation without an automatic resend. This is not a hard total HTTP deadline: DNS, headers, decoding and an in-progress socket read cannot be interrupted by checks between body chunks. Discord/ntfy accept the successful response status without consuming its body. See [HTTPX timeouts](https://www.python-httpx.org/advanced/timeouts/).

## Manual real-GPU ntfy checklist

Use a Linux NVIDIA machine you control. The commands below are for **Bash**. Pick a fresh home directory so you do not overwrite your existing monitor config. Use a local filesystem with reliable SQLite WAL/file locking. On RunPod, check workspace storage before choosing a persistent home.

1. Install from an authenticated checkout:

   ```sh
   python3 -m venv .venv
   source .venv/bin/activate
   python -m pip install -e .
   export IDLESTOP_HOME="$HOME/.idlestop-phase2-check"
   ```

2. Subscribe to your chosen topic in the ntfy app. Enter the same real topic into the shell without echoing it or writing it into command history:

   ```sh
   read -r -s -p 'ntfy topic (hidden): ' IDLESTOP_NTFY_TOPIC
   printf '\n'
   export IDLESTOP_NTFY_TOPIC
   idlestop init --ntfy-topic-env IDLESTOP_NTFY_TOPIC
   ```

   Enter your **whole-machine USD/hour** when prompted (or deliberately accept a matching published estimate). Do not leave it unknown if you need the dollar-estimate acceptance check. Confirm a test notification arrives on the phone and that it contains the estimated rate. Config should contain only `ntfy_topic_env: IDLESTOP_NTFY_TOPIC`, never the topic itself. A rejected/unknown price is not a successful dollar-estimate check.

3. Check real GPU visibility:

   ```sh
   idlestop doctor
   ```

   Confirm the expected visible GPUs and backend. Container PID limitations are acceptable when reported, but missing utilization must remain unknown. Do not use `--mock` for this real-GPU acceptance step.

4. For a short dry-run-only trial, change detection to a one-minute grace and two-minute idle window; defaults elsewhere remain safe:

   ```sh
   python - <<'PY'
   from idlestop.config import load_config, resolve_home
   import yaml
   home = resolve_home()
   config = load_config(home)
   config.detection.startup_grace = 60
   config.detection.idle_window = 120
   (home / 'config.yaml').write_text(yaml.safe_dump(config.model_dump(mode='json'), sort_keys=False))
   PY
   idlestop start
   idlestop status
   ```

5. Leave all GPUs unused for about three minutes (network warm-up/grace plus qualification). A download, active GPU, keep-alive process, or pause should prevent eligibility. Confirm **one** idle notification arrives with an estimated dollar rate, observation-window rental cost, and dry-run wording. Confirm the machine remains running.
6. Allow additional idle observations, then inspect:

   ```sh
   idlestop report --today
   idlestop report --today --json
   idlestop logs
   ```

   Waste should equal recorded qualified-idle seconds × the snapshot rate / 3600, rounded to cents. Very short/low-price intervals may round to zero. Potential savings remain zero until the configured ten-minute cancel window has elapsed; actual saved dollars remain zero. Keep qualification-window rental cost separate from report waste. Continued idle should not send repeated alerts.
7. Verify controls and stop **monitoring**, not the machine:

   ```sh
   idlestop pause 2h
   idlestop resume
   idlestop stop
   idlestop report --all
   ```

   Resume starts a fresh qualification window; the notification cooldown still applies. Restore default 20-minute grace / 30-minute idle window after testing.

Record GPU/driver/backend, observed price source, phone test/idle-push outcomes, and report totals. Share pass/fail notes without topics, webhook URLs, tokens, or environment dumps. This checklist never enables enforcement or tests provider stopping; use the separate Phase 3 checklist for that approved scope.
