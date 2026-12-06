"""Phase 1 commands: local observation and controls only."""

from __future__ import annotations

import json
import os
import sqlite3
import time
from collections import deque
from pathlib import Path
from typing import NoReturn, Optional

import typer
import yaml
from pydantic import ValidationError
from rich.console import Console
from rich.live import Live
from rich.table import Table

from idlestop import __version__
from idlestop.clock import FakeClock
from idlestop.config import Config, load_config, parse_duration, resolve_home, save_config
from idlestop.daemon import Daemon, running_pid, spawn, stop_daemon, validate_dry_run
from idlestop.detector import Detector
from idlestop.gpu.base import BackendUnavailable
from idlestop.gpu.mock import MockBackend, load_scenario
from idlestop.gpu.select import real_backend
from idlestop.policy import DryRunPolicy
from idlestop.storage import Storage

app = typer.Typer(
    no_args_is_help=True,
    pretty_exceptions_enable=False,
    help="Watch idle GPUs in DRY RUN. No telemetry; no machine stop in Phase 1.",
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


@app.command("init")
def initialize(
    ctx: typer.Context,
    home: Optional[Path] = typer.Option(None, "--home"),
    yes: bool = typer.Option(False, "--yes", help="Write safe defaults without prompts."),
) -> None:
    """Create a dry-run config. Notification/provider setup arrives in later phases."""
    directory = _home(ctx, home)
    config = Config()
    # Official environment variable, verified 2026-12-06:
    # https://docs.runpod.io/pods/templates/environment-variables
    if os.environ.get("RUNPOD_POD_ID"):
        config.provider = "runpod"
        console.print("RunPod environment detected. Recommend IDLESTOP_HOME=/workspace/.idlestop.")
    backend = None
    try:
        backend = real_backend()
        reading = backend.sample(time.time())
        console.print(f"Visible GPUs: {len(reading.samples)} via {type(backend).__name__}.")
        if reading.errors:
            console.print("GPU telemetry incomplete; doctor can check the setup.")
    except BackendUnavailable:
        console.print("No local NVIDIA GPU backend. Use demo or start --mock on a Mac.")
    finally:
        if backend is not None:
            backend.close()
    if not yes:
        price = typer.prompt(
            "Whole-machine USD/hour (blank = unknown)", default="", show_default=False
        )
        if price:
            try:
                config = Config.model_validate({**config.model_dump(), "price_per_hour": price})
            except ValidationError:
                _fail("Price must be a finite non-negative USD/hour value.")
    try:
        save_config(directory, config)
    except FileExistsError:
        _fail("config.yaml already exists; edit it explicitly. Nothing overwritten.")
    except OSError:
        _fail("Cannot write config.yaml; check directory permissions.")
    console.print(f"DRY RUN config created at {directory / 'config.yaml'}", markup=False)
    console.print(
        "Price is estimated; provider APIs, notifications, and cost reports "
        "are not enabled in Phase 1."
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
) -> None:
    """Start the monitor; --mock works without a GPU, including on a Mac."""
    directory = _home(ctx, home)
    config = _config(directory)
    try:
        validate_dry_run(config, enforce or terminate_ack)
        if mock:
            load_scenario(mock)
    except ValueError as error:
        _fail(str(error))
    if running_pid(directory) is not None:
        _fail("Daemon already running for this home.")
    console.print("DRY RUN — no machine will be stopped.")
    if foreground:
        try:
            Daemon(directory, config, mock=mock).run()
        except (OSError, RuntimeError, ValueError, sqlite3.Error) as error:
            _fail(
                f"Daemon could not run ({type(error).__name__}); check doctor and permissions.",
                1,
            )
        return
    try:
        process = spawn(directory, mock)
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
    console.print(f"DRY RUN | {payload['state']} | pid {pid} | {payload['backend']}")
    console.print(f"Provider setting: {payload['provider']} (no provider API calls in Phase 1)")
    console.print(str(payload["reason"]), markup=False)
    console.print(
        f"Idle qualification: {payload['idle_minutes']} min; "
        f"sample age: {payload['sample_age_seconds']:.1f}s"
    )
    console.print(
        f"Seconds until idle window: {payload['seconds_until_idle']}; no warning/stop is scheduled."
    )
    console.print(f"Pause until (Unix seconds): {payload['pause_until']}")
    price = payload.get("price_per_hour")
    console.print(
        f"Estimated whole-machine price: ${price}/hour"
        if price is not None
        else "Price unknown; set price_per_hour in config.yaml."
    )
    console.print("Today's estimated waste: available in Phase 2.")
    console.print_json(data=payload["gpus"])


def _control(ctx: typer.Context, home: Optional[Path], command: str, duration: float = 0) -> None:
    directory = _home(ctx, home)
    if running_pid(directory) is None:
        _fail("Daemon is not running; start it before sending controls.", 1)
    database = Storage(directory)
    try:
        if command == "pause":
            request_id = database.request("pause", time.time(), duration)
        else:
            request_id = database.request("resume", time.time())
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
        with path.open() as stream:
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
    scenario: str = "training_then_forgotten",
    home: Optional[Path] = typer.Option(None, "--home"),
    seconds: float = typer.Option(30.0, "--seconds", min=0, max=55),
) -> None:
    """Fast-forward a scenario. No disk state, network, hooks, or provider calls."""
    try:
        definition = load_scenario(scenario)
    except ValueError as error:
        _fail(str(error))
    config = Config()
    config.detection.keepalive_processes = definition.keepalive_processes
    clock = FakeClock()
    backend = MockBackend(definition, clock)
    detector = Detector(config.detection, clock.monotonic())
    policy = DryRunPolicy()
    transitions = []
    events = sorted(definition.events, key=lambda e: e.at)
    paused_until = 0.0
    frames = max(1, min(300, int(seconds * 10)))
    frame_step = max(1, int(definition.duration / config.detection.sample_interval / frames))
    tick = 0
    console.print(f"DRY RUN demo: {definition.name}. No real machine actions.")
    console.print("Dollar estimates arrive in Phase 2; no price is assumed.")
    with Live(console=console, refresh_per_second=10, transient=True) as live:
        while clock.monotonic() < definition.duration:
            while events and events[0].at <= clock.monotonic():
                event = events.pop(0)
                paused_until = clock.monotonic() + event.duration if event.command == "pause" else 0
                detector.reset()
            result = detector.update(
                backend.batch(), clock.monotonic(), paused=clock.monotonic() < paused_until
            )
            transition = policy.update(result, clock.time())
            if transition:
                transitions.append((clock.monotonic(), transition))
            if tick % frame_step == 0:
                table = Table(title=f"{definition.name} · DRY RUN")
                for column in ("Simulated hours", "GPU average", "State", "Reason"):
                    table.add_column(column)
                table.add_row(
                    f"{clock.monotonic() / 3600:.2f}",
                    f"{result.avg_util:.0f}%",
                    policy.state.value,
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
    console.print("Demo complete. No machine was stopped.")
    backend.close()


@app.command()
def doctor(
    ctx: typer.Context,
    home: Optional[Path] = typer.Option(None, "--home"),
    mock: Optional[str] = typer.Option(None, "--mock"),
) -> None:
    """Check local setup. No notification tests or provider network calls in Phase 1."""
    directory = _home(ctx, home)
    config = _config(directory)
    console.print("[green]✓[/green] Configuration valid")
    failed = False
    try:
        validate_dry_run(config)
        console.print("[green]✓[/green] DRY RUN; no enforce-capable adapter installed")
    except ValueError:
        console.print("[red]✗[/red] Enforce/terminate requested; unavailable in Phase 1")
        failed = True
    backend = None
    try:
        backend = MockBackend(load_scenario(mock), FakeClock()) if mock else real_backend()
        reading = backend.sample(time.time())
        if reading.errors or not reading.samples:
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
    console.print(
        f"Provider setting: {config.provider}; detection/credentials/notifications "
        "are deferred. No network calls."
    )
    console.print(
        "Daemon running." if running_pid(directory) else "Daemon not running (start it to monitor)."
    )
    if failed:
        raise typer.Exit(1)
