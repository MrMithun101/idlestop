"""Dry-run defaults, explicit enforcement, cost reports and setup checks."""

from __future__ import annotations

import json
import os
import sqlite3
import time
from collections import deque
from pathlib import Path
from typing import NoReturn, Optional

import click
import typer
import yaml
from pydantic import ValidationError
from rich.console import Console
from rich.live import Live
from rich.table import Table

from idlestop import __version__
from idlestop.clock import FakeClock, RealClock
from idlestop.config import Config, load_config, parse_duration, resolve_home, save_config
from idlestop.cost import (
    PriceCatalog,
    PriceQuote,
    amount,
    dollars,
    local_provider,
    usd,
    would_have_saved_seconds,
)
from idlestop.daemon import Daemon, running_pid, spawn, stop_daemon, validate_start
from idlestop.detector import Detector
from idlestop.diagnose import Diagnoser, DiagnosisWindow
from idlestop.diagnosis_reporting import summarize_diagnoses
from idlestop.enforcement import close_provider
from idlestop.gpu.base import BackendUnavailable, valid_gpu_telemetry
from idlestop.gpu.mock import MockBackend, load_scenario
from idlestop.gpu.select import real_backend
from idlestop.host import HostCollector
from idlestop.notify.base import configured
from idlestop.policy import DryRunPolicy
from idlestop.providers.base import NoProvider, ProviderError
from idlestop.providers.select import inventory_check, select_provider
from idlestop.reporting import build_report
from idlestop.storage import Storage

app = typer.Typer(
    no_args_is_help=True,
    pretty_exceptions_enable=False,
    help="Estimate idle GPU waste. DRY RUN by default; explicit enforcement can stop the machine.",
)
console = Console()


def _fail(message: str, code: int = 2) -> NoReturn:
    console.print(message, style="red", markup=False)
    raise typer.Exit(code)


def _home(ctx: typer.Context, local: Optional[Path]) -> Path:
    return resolve_home(local if local is not None else ctx.obj)


def _config(home: Path) -> Config:
    try:
        return load_config(home)
    except ValidationError as error:
        # Exclude inputs and contexts: validation errors can contain credentials.
        fields = [".".join(str(p) for p in item["loc"]) or "config" for item in error.errors()]
        _fail(
            "Invalid config fields: " + ", ".join(fields) + ". Check config.yaml and the reference."
        )
    except (OSError, yaml.YAMLError, ValueError):
        _fail("Cannot read config.yaml; check YAML syntax and file permissions (values omitted).")
    raise AssertionError("unreachable")


@app.callback(invoke_without_command=True)
def main(
    ctx: typer.Context,
    home: Optional[Path] = typer.Option(None, "--home"),
    version: bool = typer.Option(False, "--version", is_eager=True),
) -> None:
    """Use --home here or after any command to select a local state directory."""
    ctx.obj = home
    if version:
        console.print(__version__)
        raise typer.Exit()


def _validated_price(value: Optional[float]) -> Optional[float]:
    if value is not None:
        try:
            amount(value)
        except ValueError:
            _fail("Price must be finite and non-negative USD/hour.")
    return value


def _test_notifications(config: Config, price: PriceQuote) -> bool:
    notifiers = configured(config.notify)
    if not notifiers:
        console.print("No notification channels configured; no request sent.")
        return True
    lead = "Price unknown" if price.hourly is None else f"${usd(price.hourly)}/h estimated"
    message = f"{lead} | idlestop test notification (dry run). No machine action."
    success = True
    for notifier in notifiers:
        delivery = notifier.send(message)
        success = success and delivery.success
        console.print(f"Notification {delivery.channel}: {delivery.detail}.", markup=False)
    console.print("HTTP acceptance does not prove phone delivery; check your selected app.")
    return success


@app.command("init")
def initialize(
    ctx: typer.Context,
    home: Optional[Path] = typer.Option(None, "--home"),
    yes: bool = typer.Option(
        False, "--yes", help="Use defaults; test only explicitly configured channels."
    ),
    price: Optional[float] = typer.Option(None, "--price", help="USD/hour for the whole machine."),
    provider: Optional[str] = typer.Option(None, "--provider"),
    ntfy_topic_env: Optional[str] = typer.Option(None, "--ntfy-topic-env"),
    slack_webhook_env: Optional[str] = typer.Option(None, "--slack-webhook-env"),
    discord_webhook_env: Optional[str] = typer.Option(None, "--discord-webhook-env"),
    ntfy_base_url: str = typer.Option("https://ntfy.sh", "--ntfy-base-url"),
    pre_stop_hook: Optional[str] = typer.Option(None, "--pre-stop-hook"),
) -> None:
    """Create dry-run config and send a test to each explicitly selected channel."""
    directory = _home(ctx, home)
    if (directory / "config.yaml").exists():
        _fail("config.yaml already exists; edit it explicitly. Nothing overwritten or sent.")
    config = Config()
    # https://docs.runpod.io/pods/templates/environment-variables (verified 2026-12-06)
    if os.environ.get("RUNPOD_POD_ID"):
        config.provider = "runpod"
        console.print(
            "RunPod detected. Check storage, then consider IDLESTOP_HOME=/workspace/.idlestop."
        )
    elif local_provider("auto") == "vast":
        config.provider = "vast"
        console.print("Vast.ai detected. Verify persistent storage for IDLESTOP_HOME and backups.")
    data = config.model_dump()
    data["provider"] = provider or config.provider
    data["price_per_hour"] = _validated_price(price)
    data["action"] = {**config.action.model_dump(), "pre_stop_hook": pre_stop_hook}
    data["notify"] = {
        "ntfy_topic_env": ntfy_topic_env,
        "slack_webhook_env": slack_webhook_env,
        "discord_webhook_env": discord_webhook_env,
        "ntfy_base_url": ntfy_base_url,
    }
    try:
        config = Config.model_validate(data)
    except ValidationError:
        _fail(
            "Invalid provider/notification settings; use environment-variable names "
            "and a non-secret base URL."
        )
    names: list[str] = []
    backend = None
    try:
        backend = real_backend()
        reading = backend.sample(time.time())
        names = [gpu.name for gpu in reading.samples] if not reading.errors else []
        console.print(f"Visible GPUs: {len(reading.samples)} via {type(backend).__name__}.")
        if reading.errors:
            console.print("GPU telemetry incomplete; doctor can check the setup.")
    except BackendUnavailable:
        console.print("No local NVIDIA GPU backend. Use demo or start --mock on a Mac.")
    finally:
        if backend is not None:
            backend.close()
    catalog = PriceCatalog.bundled()
    quote = catalog.resolve(
        names, local_provider(config.provider), config_price=config.price_per_hour
    )
    if quote.hourly is not None:
        console.print(
            f"Estimated whole-machine rate: ${usd(quote.hourly)}/hour ({quote.source}).",
            markup=False,
        )
    if not yes:
        if price is None:
            value = typer.prompt(
                "Whole-machine USD/hour (blank = keep estimate or unknown)",
                default="",
                show_default=False,
            )
            if value:
                try:
                    config = Config.model_validate({**config.model_dump(), "price_per_hour": value})
                except ValidationError:
                    _fail("Price must be a finite non-negative USD/hour value.")
        if not configured(config.notify):
            channel = typer.prompt(
                "Notification channel",
                default="none",
                type=click.Choice(["none", "ntfy", "slack", "discord"]),
            )
            if channel != "none":
                reference = typer.prompt("Environment-variable name (never paste its secret value)")
                field = {
                    "ntfy": "ntfy_topic_env",
                    "slack": "slack_webhook_env",
                    "discord": "discord_webhook_env",
                }[channel]
                try:
                    config = Config.model_validate(
                        {
                            **config.model_dump(),
                            "notify": {**config.notify.model_dump(), field: reference},
                        }
                    )
                except ValidationError:
                    _fail("Use an environment-variable name, never its secret value.")
    if not yes and pre_stop_hook is None:
        hook = typer.prompt(
            "Pre-stop shell hook (blank = none; runs in test-stop/enforce, never dry run)",
            default="",
            show_default=False,
        )
        config.action.pre_stop_hook = hook or None
    try:
        save_config(directory, config)
    except FileExistsError:
        _fail("config.yaml already exists; nothing overwritten or sent.")
    except OSError:
        _fail("Cannot write config.yaml; check directory permissions.")
    console.print(f"DRY RUN config created at {directory / 'config.yaml'}", markup=False)
    quote = catalog.resolve(
        names, local_provider(config.provider), config_price=config.price_per_hour
    )
    if not _test_notifications(config, quote):
        _fail(
            "Config saved; notification test failed. Fix its environment and run "
            "doctor --test-notification.",
            1,
        )
    console.print(
        "Dry run executes no hook or provider mutation. "
        "Review doctor/test-stop and safety.md before explicitly enabling enforce."
    )


@app.command()
def start(
    ctx: typer.Context,
    home: Optional[Path] = typer.Option(None, "--home"),
    foreground: bool = typer.Option(False, "--foreground"),
    enforce: bool = typer.Option(False, "--enforce"),
    mock: Optional[str] = typer.Option(
        None, "--mock", help="Replay a scenario at real-time cadence."
    ),
    terminate_ack: bool = typer.Option(False, "--i-understand-terminate-deletes-data"),
    price: Optional[float] = typer.Option(
        None, "--price", help="Whole-machine USD/hour for this run."
    ),
) -> None:
    """Start the monitor; --mock works without a GPU, including on a Mac."""
    directory = _home(ctx, home)
    config = _config(directory)
    _validated_price(price)
    try:
        enabled = validate_start(config, enforce, terminate_ack, mock)
        if mock:
            load_scenario(mock)
    except ValueError as error:
        _fail(str(error))
    if running_pid(directory) is not None:
        _fail("Daemon already running for this home.")
    console.print(
        f"ENFORCING — {config.action.mode} is enabled after warning and safety checks."
        if enabled
        else "DRY RUN — no machine will be stopped."
    )
    if foreground:
        try:
            Daemon(
                directory,
                config,
                mock=mock,
                price=price,
                enforce=enabled,
                terminate_ack=terminate_ack,
            ).run()
        except (OSError, RuntimeError, ValueError, sqlite3.Error) as error:
            _fail(
                f"Daemon could not run ({type(error).__name__}); check doctor and permissions.",
                1,
            )
        return
    try:
        process = spawn(directory, mock, price, enforce=enabled, terminate_ack=terminate_ack)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if process.poll() is not None:
                _fail(
                    "Daemon exited during startup. Run start --foreground or doctor for details.", 1
                )
            pid = running_pid(directory)
            if pid is not None:
                # Wait for initialized status, not only acquisition of the pidfile lock.
                if (directory / "idlestop.db").exists():
                    with_status = Storage(directory)
                    try:
                        status = with_status.read_status()
                    finally:
                        with_status.close()
                    if status is not None and status.get("pid") == process.pid:
                        console.print(f"Monitoring in background (pid {pid}).")
                        return
            time.sleep(0.05)
        _fail("Startup not confirmed within 10s; check status before starting again.", 1)
    except OSError:
        _fail("Cannot spawn daemon; check local directory permissions.", 1)


@app.command()
def stop(ctx: typer.Context, home: Optional[Path] = typer.Option(None, "--home")) -> None:
    """Stop only the monitoring daemon, never the machine."""
    directory = _home(ctx, home)
    try:
        if not stop_daemon(directory):
            _fail("Daemon is not running; no process signalled.", 1)
    except OSError:
        _fail("Cannot signal the daemon; check ownership and process identity.", 1)
    deadline = time.monotonic() + 5
    while running_pid(directory) is not None and time.monotonic() < deadline:
        time.sleep(0.05)
    if running_pid(directory) is not None:
        _fail("Stop requested; daemon is still flushing. Check status.", 1)
    console.print("Monitoring stopped. Machine unchanged.")


@app.command()
def status(
    ctx: typer.Context,
    home: Optional[Path] = typer.Option(None, "--home"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    """Current state, visible GPU utilization, and dry-run qualification time."""
    directory = _home(ctx, home)
    pid = running_pid(directory)
    if pid is None:
        if json_output:
            console.print_json(data={"running": False})
        else:
            console.print("Daemon is not running.")
        raise typer.Exit(1)
    try:
        database = Storage(directory)
        try:
            payload = database.read_status()
        finally:
            database.close()
    except (sqlite3.Error, OSError, ValueError):
        _fail("Cannot read daemon status.", 1)
    if payload is None:
        _fail("Daemon is starting; status not available yet.", 1)
    payload["running"] = True
    payload["sample_age_seconds"] = max(0.0, time.time() - float(str(payload["ts"])))
    if json_output:
        console.print_json(data=payload)
        return
    console.print(f"{payload['mode']} | {payload['state']} | pid {pid} | {payload['backend']}")
    console.print(
        f"Provider: {payload.get('provider_description', payload['provider'])}", markup=False
    )
    console.print(str(payload["reason"]), markup=False)
    console.print(
        f"Idle qualification: {payload['idle_minutes']} min; "
        f"sample age: {payload['sample_age_seconds']:.1f}s"
    )
    console.print(
        f"Seconds until idle window: {payload['seconds_until_idle']}; "
        f"seconds until stop-flow eligibility: {payload.get('seconds_until_stop')}"
    )
    console.print(f"Pause until (Unix seconds): {payload['pause_until']}")
    price = payload.get("price_per_hour")
    console.print(
        f"Estimated whole-machine price: ${price}/hour"
        if price is not None
        else "Price unknown; set price_per_hour in config.yaml."
    )
    waste = payload.get("today_estimated_waste_dollars")
    if waste is None:
        console.print("Today's waste is unpriced for some idle time; use report for details.")
    else:
        console.print(f"Today's estimated qualified-idle waste: ${waste}.")
    if payload.get("price_quote") is not None:
        console.print_json(data=payload["price_quote"])
    console.print_json(data=payload["gpus"])


@app.command("report")
def report_command(
    ctx: typer.Context,
    home: Optional[Path] = typer.Option(None, "--home"),
    today: bool = typer.Option(False, "--today"),
    week: bool = typer.Option(False, "--week"),
    all_history: bool = typer.Option(False, "--all"),
    json_output: bool = typer.Option(False, "--json"),
    price: Optional[float] = typer.Option(
        None, "--price", help="Explicit what-if whole-machine USD/hour."
    ),
) -> None:
    """Observed idle hours, estimated costs, and explainable workload findings."""
    if sum((today, week, all_history)) > 1:
        _fail("Choose only one of --today, --week, or --all.")
    _validated_price(price)
    directory = _home(ctx, home)
    database = None
    try:
        if (directory / "idlestop.db").exists():
            database = Storage(directory)
        result = build_report(
            database, "all" if all_history else "week" if week else "today", price_override=price
        )
    except (sqlite3.Error, OSError, ValueError):
        _fail("Cannot read report data; check schema, timestamps, and local permissions.", 1)
    finally:
        if database is not None:
            database.close()
    if json_output:
        console.print_json(data=result)
        return
    wasted = result["estimated_waste_dollars"]
    console.print(
        f"${wasted} estimated waste"
        if wasted is not None
        else "Dollar total unknown: some idle time has no price."
    )
    console.print(f"Qualified idle: {result['idle_hours']:.4f} hours ({result['period']}).")
    saved = result["estimated_saved_dollars"]
    console.print(
        f"Estimated saved: ${saved} (accepted-request forecast; shutdown/billing unconfirmed)."
        if saved is not None
        else "Saved estimate unknown: an accepted request has no price."
    )
    if saved is None:
        console.print(
            f"Priced saved subtotal only: ${result['priced_saved_subtotal_dollars']} estimated; "
            f"unpriced saved seconds: {result['unpriced_saved_seconds']}."
        )
    potential = result["estimated_would_have_saved_dollars"]
    console.print(
        f"Estimated would-have-saved: ${potential}"
        if potential is not None
        else "Would-have-saved dollars unknown; unpriced idle time is present."
    )
    if wasted is None:
        console.print(
            f"Priced subtotal only: ${result['priced_waste_subtotal_dollars']} estimated; "
            f"unpriced seconds: {result['unpriced_idle_seconds']}."
        )
    if result["is_what_if"]:
        console.print("WHAT-IF price override; historical snapshots unchanged.")
    console.print("Biggest idle periods (clipped to report window):")
    console.print_json(data=result["biggest_idle_periods"])
    _print_findings(result)
    _print_attribution(result)
    notes = result["notes"]
    for note in notes if isinstance(notes, list) else []:
        console.print(str(note), markup=False)


def _print_findings(result: dict[str, object]) -> None:
    console.print(
        f"Workload findings ({result.get('diagnosis_window_count', 0)} completed windows):"
    )
    findings = result.get("findings", [])
    if not findings:
        console.print("No qualifying findings in the available evidence.")
    for finding in findings if isinstance(findings, list) else []:
        if isinstance(finding, dict):
            console.print(str(finding["finding"]), markup=False)
            console.print(f"  Suggested fix: {finding['suggested_fix']}", markup=False)
            evidence = finding["evidence"]
            console.print(
                f"  Evidence: {finding['matched_windows']} window(s), "
                f"{float(evidence['observed_seconds']) / 60:.1f} observed minutes, "
                f"{100 * float(evidence['coverage_fraction']):.1f}% coverage.",
                markup=False,
            )
    notes = result.get("diagnosis_notes", [])
    for note in notes if isinstance(notes, list) else []:
        console.print(str(note), markup=False)


def _print_attribution(result: dict[str, object]) -> None:
    console.print("Idle-holder attribution (GPU time shares; no per-user dollar charges):")
    users = result.get("user_attribution", [])
    if not users:
        console.print("No retained attribution evidence; collection is opt-in.")
    for user in users if isinstance(users, list) else []:
        if isinstance(user, dict):
            label = "Unknown owner" if user["uid"] is None else f"UID {user['uid']}"
            scope = "synthetic" if user["scope"] == "synthetic" else "host UID scope"
            console.print(
                f"{label} ({scope}): {user['gpu_hours']:.4f} GPU-hours "
                f"across {len(user['gpus'])} GPU(s).",
                markup=False,
            )
            memory = user["memory_mib_seconds"]
            if memory is None:
                console.print(
                    "  Memory evidence incomplete; known subtotal: "
                    f"{user['known_memory_mib_seconds'] / 3600:.2f} MiB-hours.",
                    markup=False,
                )
            else:
                console.print(f"  Observed process-memory time: {memory / 3600:.2f} MiB-hours.")
            maximum = user["max_reported_process_memory_mb"]
            if maximum is not None:
                console.print(f"  Largest reported process allocation: {maximum} MiB.")
            if user["unknown_reasons"]:
                console.print(
                    "  Evidence limits: " + ", ".join(user["unknown_reasons"]), markup=False
                )
    notes = result.get("attribution_notes", [])
    for note in notes if isinstance(notes, list) else []:
        console.print(str(note), markup=False)


@app.command("exporter")
def exporter_command(
    ctx: typer.Context,
    home: Optional[Path] = typer.Option(None, "--home"),
    port: int = typer.Option(9877, "--port", min=1, max=65535),
    host: str = typer.Option(
        "127.0.0.1", "--host", help="Literal bind IP; remote binds have no authentication."
    ),
    stale_after: Optional[str] = typer.Option(
        None, "--stale-after", help="Heartbeat age; default max(60s, three sample intervals)."
    ),
) -> None:
    """Serve persisted Prometheus metrics in foreground; no live sampling or actions."""
    from idlestop.exporter import serve_exporter

    try:
        expiry = None if stale_after is None else parse_duration(stale_after)
        serve_exporter(
            _home(ctx, home),
            host,
            port,
            expiry,
            lambda ip, bound_port: console.print(
                f"Estimated-cost metrics | http://{'[' + ip + ']' if ':' in ip else ip}:"
                f"{bound_port}/metrics | "
                "read-only foreground exporter; no authentication.",
                markup=False,
            ),
        )
    except ValueError:
        _fail("Use a literal bind IP and positive --stale-after duration; values omitted.")
    except OSError:
        _fail("Cannot bind exporter; check address availability, port and permissions.", 1)


def _control(ctx: typer.Context, home: Optional[Path], command: str, duration: float = 0) -> None:
    directory = _home(ctx, home)
    if running_pid(directory) is None:
        _fail("Daemon is not running; start it before sending controls.", 1)
    database = Storage(directory)
    try:
        if command == "pause":
            request_id = database.request("pause", time.time(), duration)
        else:
            request_id = database.request(
                "cancel" if command == "cancel" else "resume", time.time()
            )
    finally:
        database.close()
    console.print(
        f"{command.capitalize()} queued (request {request_id}); applied at the next sample."
    )


@app.command()
def pause(
    ctx: typer.Context, duration: str, home: Optional[Path] = typer.Option(None, "--home")
) -> None:
    """Suppress idle qualification, e.g. pause 2h."""
    try:
        seconds = parse_duration(duration)
    except ValueError:
        _fail("Invalid duration; use a positive value such as 30m or 2h.")
        return
    _control(ctx, home, "pause", seconds)


@app.command()
def resume(ctx: typer.Context, home: Optional[Path] = typer.Option(None, "--home")) -> None:
    """End a pause and start a fresh idle qualification window."""
    _control(ctx, home, "resume")


@app.command()
def cancel(ctx: typer.Context, home: Optional[Path] = typer.Option(None, "--home")) -> None:
    """Cancel pending warning/hook/retry work and require fresh idle qualification."""
    _control(ctx, home, "cancel")


@app.command()
def logs(
    ctx: typer.Context,
    home: Optional[Path] = typer.Option(None, "--home"),
    count: int = typer.Option(50, "-n", min=1),
    follow: bool = typer.Option(False, "--follow"),
) -> None:
    """Pretty-print the last JSONL events, optionally following new records."""
    path = _home(ctx, home) / "events.jsonl"
    if not path.exists():
        console.print("No events yet.")
        return
    try:
        with path.open(encoding="utf-8", errors="replace") as stream:
            for line in deque(stream, maxlen=count):
                _print_event(line)
            while follow:
                line = stream.readline()
                if line:
                    _print_event(line)
                else:
                    time.sleep(0.25)
    except KeyboardInterrupt:
        return


def _print_event(line: str) -> None:
    try:
        event = json.loads(line)
        console.print(
            f"{event['ts']} {event['from_state']} → {event['to_state']}: {event['reason']}",
            markup=False,
        )
    except (ValueError, KeyError, TypeError):
        console.print("Skipped an incomplete event line.")


@app.command()
def demo(
    ctx: typer.Context,
    scenario: str = typer.Argument("training_then_forgotten"),
    scenario_option: Optional[str] = typer.Option(
        None, "--scenario", help="Legacy scenario option."
    ),
    home: Optional[Path] = typer.Option(None, "--home"),
    seconds: float = typer.Option(30.0, "--seconds", min=0, max=55),
    price: Optional[float] = typer.Option(None, "--price", help="Whole-machine scenario USD/hour."),
    provider: str = typer.Option(
        "none", "--provider", help="Use runpod for sourced scenario-model estimates."
    ),
) -> None:
    """Fast-forward offline; show costs only with an explicit price/provider selection."""
    if scenario_option is not None:
        if scenario != "training_then_forgotten" and scenario != scenario_option:
            _fail("Choose one scenario, using the argument or --scenario.")
        scenario = scenario_option
    try:
        definition = load_scenario(scenario)
    except ValueError as error:
        _fail(str(error))
    _validated_price(price)
    try:
        config = Config.model_validate({"provider": provider})
    except ValidationError:
        _fail("Unknown provider setting for the demo.")
    quote = PriceCatalog.bundled().resolve(
        [definition.gpu_name] * definition.gpus, provider, cli_price=price
    )
    config.detection.keepalive_processes = definition.keepalive_processes
    clock = FakeClock()
    backend = MockBackend(definition, clock)
    diagnoser = Diagnoser(config)
    diagnosis_records: list[tuple[str, DiagnosisWindow, dict[str, object]]] = []
    detector = Detector(config.detection, clock.monotonic())
    policy = DryRunPolicy()
    transitions = []
    events = sorted(definition.events, key=lambda e: e.at)
    paused_until = 0.0
    frames = max(1, min(300, int(seconds * 10)))
    frame_step = max(1, int(definition.duration / config.detection.sample_interval / frames))
    tick = 0
    idle_intervals: list[tuple[float, float]] = []
    idle_start: Optional[float] = None
    lead = "Price unknown" if quote.hourly is None else f"${usd(quote.hourly)}/h estimated"
    console.print(f"{lead} | DRY RUN demo: {definition.name}. No real machine actions.")
    if quote.hourly is None:
        console.print(
            "Set --price or explicitly select --provider runpod for published scenario estimates."
        )
    with Live(console=console, refresh_per_second=10, transient=True) as live:
        while clock.monotonic() < definition.duration:
            while events and events[0].at <= clock.monotonic():
                event = events.pop(0)
                paused_until = clock.monotonic() + event.duration if event.command == "pause" else 0
                detector.reset()
            batch = backend.batch()
            result = detector.update(
                batch, clock.monotonic(), paused=clock.monotonic() < paused_until
            )
            window = diagnoser.update(batch, clock.monotonic(), quote, inventory_verified=True)
            if window is not None:
                diagnosis_records.append(("offline-demo", window, quote.to_dict()))
            transition = policy.update(result, clock.time())
            if transition:
                transitions.append((clock.monotonic(), transition))
                if transition.to_state == "IDLE":
                    idle_start = clock.monotonic()
                elif idle_start is not None:
                    idle_intervals.append((idle_start, clock.monotonic()))
                    idle_start = None
            if tick % frame_step == 0:
                table = Table(title=f"{definition.name} · DRY RUN")
                for column in (
                    "Simulated hours",
                    "GPU average",
                    "State",
                    "Estimated waste",
                    "Reason",
                ):
                    table.add_column(column)
                durations = sum(end - start for start, end in idle_intervals)
                if idle_start is not None:
                    durations += clock.monotonic() - idle_start
                waste = (
                    "price unknown"
                    if quote.hourly is None
                    else f"${usd(dollars(durations, quote.hourly))}"
                )
                table.add_row(
                    f"{clock.monotonic() / 3600:.2f}",
                    f"{result.avg_util:.0f}%",
                    policy.state.value,
                    waste,
                    result.reason,
                )
                live.update(table)
                if seconds:
                    time.sleep(seconds / frames)
            clock.sleep(config.detection.sample_interval)
            tick += 1
    for elapsed, transition in transitions:
        console.print(
            f"At {elapsed / 60:.2f} simulated minutes: {transition.from_state} → "
            f"{transition.to_state}. {transition.reason}",
            markup=False,
        )
    if idle_start is not None:
        idle_intervals.append((idle_start, clock.monotonic() - config.detection.sample_interval))
    qualified = sum(end - start for start, end in idle_intervals)
    potential = sum(
        would_have_saved_seconds(start, end, config.action.cancel_window, 0, end)
        for start, end in idle_intervals
    )
    console.print(
        f"Qualified idle: {qualified / 3600:.4f} hours; "
        f"would-have-saved time: {potential / 3600:.4f} hours."
    )
    if quote.hourly is not None:
        console.print(
            f"Estimated qualified-idle waste: ${usd(dollars(qualified, quote.hourly))}; "
            f"estimated would-have-saved: ${usd(dollars(potential, quote.hourly))}."
        )
    _print_findings(summarize_diagnoses(diagnosis_records, 0, clock.time()))
    console.print("Demo complete. No machine was stopped.")
    backend.close()


@app.command()
def doctor(
    ctx: typer.Context,
    home: Optional[Path] = typer.Option(None, "--home"),
    mock: Optional[str] = typer.Option(None, "--mock"),
    test_notification: bool = typer.Option(False, "--test-notification"),
    check_provider: bool = typer.Option(False, "--check-provider"),
) -> None:
    """Check GPUs/provider setup; notifications require --test-notification."""
    directory = _home(ctx, home)
    config = _config(directory)
    console.print("[green]✓[/green] Configuration valid")
    failed = False
    console.print("Configured mode: " + ("ENFORCING" if config.enforce else "DRY RUN"))
    console.print(
        f"Action: {config.action.mode}; terminate still requires acknowledgement at start."
    )
    backend = None
    names: list[str] = []
    uuids: list[str] = []
    try:
        backend = MockBackend(load_scenario(mock), FakeClock()) if mock else real_backend()
        reading = backend.sample(time.time())
        names = [g.name for g in reading.samples] if not reading.errors else []
        uuids = [g.uuid for g in reading.samples] if not reading.errors else []
        if reading.errors or not valid_gpu_telemetry(reading.samples, reading.expected_uuids):
            failed = True
            console.print("[red]✗[/red] GPU telemetry incomplete; unknown = active")
        else:
            console.print(
                f"[green]✓[/green] {len(reading.samples)} GPU(s) via {type(backend).__name__}"
            )
        if not reading.process_visibility:
            console.print(
                "Process names/users may be unavailable: container/host PID namespace mismatch."
            )
            if config.detection.keepalive_processes:
                failed = True
                console.print("[red]✗[/red] Required keep-alive process visibility is unknown")
        elif config.detection.keepalive_processes and not mock:
            host = HostCollector().collect(time.time(), time.monotonic(), True)
            if not host.process_visibility:
                failed = True
                console.print("[red]✗[/red] Required keep-alive host process visibility is unknown")
    except (BackendUnavailable, ValueError):
        console.print(
            "[red]✗[/red] NVML/nvidia-smi unavailable. On a Mac use --mock active_training."
        )
        failed = True
    finally:
        if backend is not None:
            backend.close()
    console.print(
        "Container caveat: visible devices/PIDs may be only part of the physical host; "
        "full host coverage is unverified."
    )
    provider_checked = False
    try:
        selected_provider = NoProvider() if mock else select_provider(config)
        console.print(f"Provider: {selected_provider.describe()}", markup=False)
        do_check = not mock and (check_provider or config.provider not in ("auto", "none"))
        if do_check:
            provider_checked = True
            check = selected_provider.check_credentials()
            console.print(f"Provider credential/action check: {check.detail}", markup=False)
            if not check.success:
                failed = True
            coverage, reason = inventory_check(
                uuids, check.gpu_count, config.action.full_machine_gpu_uuids
            )
            console.print(f"Full assigned GPU inventory: {reason}", markup=False)
            failed = failed or (config.enforce and not coverage)
            for warning in check.warnings:
                console.print(warning, markup=False)
        else:
            console.print(
                "Provider mutation permission is unverified. Explicit provider config or "
                "--check-provider enables credential checks; mock never does."
            )
            if config.enforce and selected_provider.name == "none":
                failed = True
        close_provider(selected_provider)
    except ProviderError as error:
        console.print(f"Provider check failed: {error.detail}", markup=False)
        failed = True
    console.print(
        "Safety hook configured; only test-stop/enforce executes it."
        if config.action.pre_stop_hook
        else "No safety hook configured."
    )
    if test_notification:
        quote = PriceCatalog.bundled().resolve(
            names, local_provider(config.provider), config_price=config.price_per_hour
        )
        failed = not _test_notifications(config, quote) or failed
    else:
        if mock or (
            not provider_checked
            and config.provider in ("auto", "none")
            and not config.providers.allow_metadata_detection
        ):
            console.print("No network calls. Add --test-notification to test configured channels.")
        else:
            console.print("No notification test sent; add --test-notification to test channels.")
    console.print(
        "Daemon running." if running_pid(directory) else "Daemon not running (start it to monitor)."
    )
    if failed:
        raise typer.Exit(1)


@app.command("test-stop")
def test_stop(
    ctx: typer.Context,
    home: Optional[Path] = typer.Option(None, "--home"),
    wait_cancel_window: bool = typer.Option(
        False, "--wait-cancel-window", help="Also wait the configured window during this NOOP."
    ),
) -> None:
    """Provider NOOP setup check; any real configured safety hook WILL execute."""
    from idlestop.testflow import noop_check

    directory = _home(ctx, home)
    config = _config(directory)
    if running_pid(directory) is not None:
        _fail("Stop the monitor for this home before test-stop; no check or hook executed.")
    backend = None
    selected = None
    success = False
    try:
        backend = real_backend()
        selected = select_provider(config)
        if selected.name == "none":
            _fail("No local provider selected; configure one before test-stop.", 1)
        success = noop_check(
            directory,
            config,
            backend,
            selected,
            RealClock(),
            wait_cancel_window,
            lambda message, ok: console.print(
                ("✓ " if ok else "✗ ") + message, style="green" if ok else "red", markup=False
            ),
        )
    except typer.Exit:
        raise
    except (OSError, RuntimeError, ValueError, sqlite3.Error) as error:
        _fail(
            f"NOOP check could not complete ({type(error).__name__}); review setup and hook logs.",
            1,
        )
    except KeyboardInterrupt:
        _fail("NOOP interrupted; effect cleanup requested.", 1)
    finally:
        try:
            if selected is not None:
                close_provider(selected)
        finally:
            if backend is not None:
                backend.close()
    if not success:
        _fail("NOOP checks did not pass; review the failed steps before enabling enforcement.", 1)
