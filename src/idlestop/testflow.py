"""NOOP setup verification: real configured hook, provider dry=True only."""

from __future__ import annotations

import os
import signal
from collections.abc import Callable
from pathlib import Path
from types import FrameType
from typing import Any, Optional

from idlestop.clock import Clock
from idlestop.config import Config
from idlestop.cost import PriceCatalog, usd
from idlestop.daemon import ProcessLock
from idlestop.enforcement import close_provider
from idlestop.gpu.base import GpuBackend, valid_gpu_telemetry
from idlestop.hooks import Command
from idlestop.host import HostCollector
from idlestop.notify.base import configured
from idlestop.providers.base import Provider
from idlestop.providers.select import inventory_check
from idlestop.storage import Storage


def noop_check(
    home: Path,
    config: Config,
    backend: GpuBackend,
    provider: Provider,
    clock: Clock,
    wait_cancel_window: bool,
    report: Callable[[str, bool], None],
) -> bool:
    lock = ProcessLock(home)
    lock.acquire()
    db: Storage | None = None
    hook: Command | None = None
    interrupted = False
    handlers: dict[signal.Signals, int | Callable[[int, Optional[FrameType]], Any] | None] = {}

    def interrupt(signum: int, frame: Optional[FrameType]) -> None:
        nonlocal interrupted
        interrupted = True

    try:
        db = Storage(home)
        for signum in (signal.SIGTERM, signal.SIGINT):
            handlers[signum] = signal.signal(signum, interrupt)

        def step(message: str, success: bool) -> None:
            assert db is not None
            report(message, success)
            db.record_message(clock.time(), "NOOP_TEST", message)
            db.write_status(
                {
                    "pid": os.getpid(),
                    "ts": clock.time(),
                    "mode": "NOOP TEST",
                    "state": "NOOP_TEST",
                    "reason": message,
                    "backend": type(backend).__name__,
                    "provider": provider.name,
                    "provider_description": provider.describe(),
                    "idle_minutes": 0,
                    "seconds_until_idle": None,
                    "pause_until": 0,
                    "gpus": [],
                    "today_estimated_waste_dollars": None,
                }
            )

        def cancelled() -> bool:
            assert db is not None
            controls = db.controls(clock.time(), clock.monotonic())
            return interrupted or controls.cancelled or clock.time() < controls.pause_until

        def gpu_check(count: int | None) -> tuple[bool, list[str]]:
            reading = backend.sample(clock.time())
            uuids = [gpu.uuid for gpu in reading.samples]
            complete = not reading.errors and valid_gpu_telemetry(
                reading.samples, reading.expected_uuids
            )
            if not complete:
                step("GPU telemetry: invalid utilization, memory, or observed inventory", False)
                return False, []
            process_visible = reading.process_visibility
            if config.detection.keepalive_processes and process_visible:
                host = HostCollector().collect(clock.time(), clock.monotonic(), True)
                process_visible = host.process_visibility
            if config.detection.keepalive_processes and not process_visible:
                step("GPU telemetry: required keep-alive process visibility unknown", False)
                return False, []
            valid, detail = inventory_check(uuids, count, config.action.full_machine_gpu_uuids)
            step("GPU telemetry/full assigned inventory: " + detail, complete and valid)
            return complete and valid, [gpu.name for gpu in reading.samples]

        step(
            "NOOP setup check: any configured hook WILL run; "
            "no provider mutation or Generic action command",
            True,
        )
        check = provider.check_credentials()
        step("Provider preflight: " + check.detail, check.success)
        for warning in check.warnings:
            step(warning, True)
        valid, names = gpu_check(check.gpu_count)
        close_provider(provider)
        if not check.success or not valid or cancelled():
            step("NOOP aborted before hook: prerequisite failed, pause, cancel, or signal", False)
            return False
        quote = PriceCatalog.bundled().resolve(
            names, provider.name, config_price=config.price_per_hour
        )
        lead = "Price unknown" if quote.hourly is None else f"${usd(quote.hourly)}/h estimated"
        timing = "waiting" if wait_cancel_window else "skipped in NOOP only"
        message = (
            f"{lead} | idlestop NOOP test warning: {provider.describe()}. "
            f"Configured cancel window {config.action.cancel_window:g}s: {timing}. "
            "Real configured safety hook will run. No machine stop/terminate request."
        )
        step(message, True)
        success = True
        for notifier in configured(config.notify):
            delivery = notifier.send(message)
            step(
                f"NOOP warning notification {delivery.channel}: {delivery.detail}", delivery.success
            )
            success = success and delivery.success
        if wait_cancel_window:
            deadline = clock.monotonic() + config.action.cancel_window
            while clock.monotonic() < deadline:
                if cancelled():
                    step("NOOP warning cancelled", False)
                    return False
                clock.sleep(min(0.1, deadline - clock.monotonic()))
        if cancelled():
            step("NOOP cancelled before hook", False)
            return False
        if config.action.pre_stop_hook:
            references = [config.providers.runpod.api_key_env, config.providers.vast.api_key_env]
            references.extend(
                value
                for name, value in config.notify.model_dump().items()
                if name.endswith("_env") and isinstance(value, str)
            )
            hook = Command(
                config.action.pre_stop_hook,
                clock.monotonic(),
                config.action.pre_stop_hook_timeout,
                references,
            )
            while True:
                if cancelled():
                    hook.close()
                    step("NOOP cancelled; hook group cleanup requested", False)
                    return False
                outcome = hook.poll(clock.monotonic())
                if outcome is not None:
                    break
                clock.sleep(0.1)
            step("NOOP safety hook: " + outcome.detail, outcome.success)
            for stream, output in (("stdout", outcome.stdout), ("stderr", outcome.stderr)):
                if output:
                    db.record_message(
                        clock.time(), "NOOP_TEST", f"Hook {stream} (bounded/redacted): {output}"
                    )
            hook.close()
            hook = None
            success = success and outcome.success
            if not outcome.success and config.action.on_hook_failure == "abort":
                return False
        else:
            step("No safety hook configured; hook step skipped", True)
        if cancelled():
            step("NOOP cancelled before provider dry check", False)
            return False
        check = provider.check_credentials()
        step("Post-hook provider preflight: " + check.detail, check.success)
        valid, _ = gpu_check(check.gpu_count)
        if not check.success or not valid or cancelled():
            return False
        result = provider.stop(dry=True)
        step("provider.stop(dry=True): " + result.detail, result.success)
        step(
            "NOOP complete; no provider mutation or Generic action command executed",
            success and result.success,
        )
        return success and result.success
    finally:
        try:
            try:
                if hook is not None:
                    hook.close()
                close_provider(provider)
            finally:
                if db is not None:
                    db.close()
        finally:
            for signum, handler in handlers.items():
                signal.signal(signum, handler)
            lock.release()
