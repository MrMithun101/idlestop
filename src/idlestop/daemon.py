"""Rootless monitor with opt-in enforcement and responsive local controls."""

from __future__ import annotations

import fcntl
import json
import os
import signal
import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from types import FrameType
from typing import IO, Any, Callable, Optional
from uuid import uuid4

from idlestop.attribution import Attributor
from idlestop.clock import Clock, RealClock
from idlestop.config import Config, load_config
from idlestop.cost import PriceCatalog, local_provider
from idlestop.detector import Detector
from idlestop.diagnose import Diagnoser
from idlestop.enforcement import Enforcement, Worker, close_provider
from idlestop.gpu.base import GpuBackend, SampleBatch
from idlestop.gpu.mock import MockBackend, load_scenario
from idlestop.gpu.select import real_backend
from idlestop.host import HostCollector, ProcessCpuCollector
from idlestop.notify.base import Dispatcher, configured, idle_message
from idlestop.policy import DryRunPolicy, State
from idlestop.providers.base import NoProvider, Provider
from idlestop.providers.select import inventory_check, select_provider
from idlestop.reporting import build_report
from idlestop.storage import Storage


def process_birth(pid: int) -> str | None:
    """PID plus creation time prevents signalling an unrelated reused PID."""
    try:
        if sys.platform.startswith("linux"):
            # /proc/PID/stat field 22; the parenthesized comm can contain spaces/`).`
            stat = Path(f"/proc/{pid}/stat").read_text()
            return stat.rsplit(")", 1)[1].split()[19]
        result = subprocess.run(
            ["ps", "-p", str(pid), "-o", "lstart="],
            capture_output=True,
            text=True,
            timeout=2,
            check=True,
        )
        return result.stdout.strip() or None
    except (OSError, subprocess.SubprocessError, IndexError):
        return None


class ProcessLock:
    def __init__(self, home: Path) -> None:
        self.home = home
        self.stream: IO[str] | None = None

    def acquire(self) -> None:
        self.home.mkdir(parents=True, exist_ok=True, mode=0o700)
        stream = (self.home / "daemon.lock").open("a+")
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            birth = process_birth(os.getpid())
            if birth is None:
                raise RuntimeError("Cannot verify process identity for a safe pidfile")
            path = self.home / "idlestop.pid"
            temporary = self.home / "idlestop.pid.tmp"
            temporary.write_text(json.dumps({"pid": os.getpid(), "birth": birth}))
            temporary.chmod(0o600)
            temporary.replace(path)
            self.stream = stream
        except BaseException:
            stream.close()
            raise

    def release(self) -> None:
        if self.stream is not None:
            try:
                (self.home / "idlestop.pid").unlink(missing_ok=True)
            finally:
                self.stream.close()
                self.stream = None


def running_pid(home: Path) -> int | None:
    path = home / "idlestop.pid"
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text())
        pid = int(payload["pid"])
        if pid < 1 or process_birth(pid) != payload["birth"]:
            return None
        with (home / "daemon.lock").open("a+") as stream:
            try:
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return None  # Stale pidfile; no process holds the lifetime lock.
            except BlockingIOError:
                return pid
    except (OSError, ValueError, KeyError, TypeError):
        return None


def stop_daemon(home: Path) -> bool:
    pid = running_pid(home)
    if pid is None:
        return False
    # Linux pidfds close the identity-check/signal race. macOS uses birth+lock checks.
    if hasattr(os, "pidfd_open") and hasattr(signal, "pidfd_send_signal"):
        descriptor = os.pidfd_open(pid)
        try:
            if running_pid(home) != pid:
                return False
            signal.pidfd_send_signal(descriptor, signal.SIGTERM)
        finally:
            os.close(descriptor)
    else:
        if running_pid(home) != pid:
            return False
        os.kill(pid, signal.SIGTERM)
    return True


def validate_start(
    config: Config, enforce: bool = False, terminate_ack: bool = False, mock: str | None = None
) -> bool:
    enabled = enforce or config.enforce
    if config.action.mode == "terminate" and not terminate_ack:
        raise ValueError(
            "mode: terminate requires --i-understand-terminate-deletes-data on every start"
        )
    if terminate_ack and config.action.mode != "terminate":
        raise ValueError(
            "Termination acknowledgement requires action.mode: terminate; "
            "it does not enable enforce"
        )
    if enabled and mock is not None:
        raise ValueError(
            "Enforcement with --mock is refused; mock telemetry cannot authorize a real action"
        )
    if enabled and config.provider in {"none", "vast"}:
        raise ValueError("Enforcement requires runpod/aws/gcp/generic; Vast waits for Phase 3b")
    return enabled


class Daemon:
    def __init__(
        self,
        home: Path,
        config: Config,
        clock: Clock | None = None,
        mock: str | None = None,
        backend: GpuBackend | None = None,
        price: float | None = None,
        enforce: bool = False,
        terminate_ack: bool = False,
        provider: Provider | None = None,
        worker: Worker | None = None,
    ) -> None:
        enabled = validate_start(config, enforce, terminate_ack, mock if provider is None else None)
        self.home = home
        self.config = config.model_copy(update={"enforce": enabled})
        self.clock = clock or RealClock()
        self.mock = mock
        self.backend = backend
        self.stopping = False
        self.price = price
        self.provider = provider
        self.worker = worker

    def run(self, max_samples: int | None = None, use_signals: bool = True) -> None:
        lock = ProcessLock(self.home)
        lock.acquire()
        database: Storage | None = None
        dispatcher: Dispatcher | None = None
        engine: Enforcement | None = None
        selected: Provider | None = None
        state = "ACTIVE"
        backend: GpuBackend | None = self.backend
        attributor = Attributor(self.config, "synthetic" if self.mock else "host_effective_uid")
        diagnosis_session = uuid4().hex
        handlers: dict[signal.Signals, int | Callable[[int, Optional[FrameType]], Any] | None] = {}
        try:
            database = Storage(self.home)
            started = self.clock.monotonic()
            detector = Detector(self.config.detection, started)
            policy = DryRunPolicy()
            catalog = PriceCatalog.bundled()
            selected = self.provider or (
                NoProvider() if self.mock else select_provider(self.config)
            )
            provider = local_provider(self.config.provider) if self.mock else selected.name
            if self.config.enforce and selected.name == "none":
                raise ValueError(
                    "No local provider available; configure a provider before enforcement"
                )
            notifiers = (
                configured(self.config.notify)
                if self.config.enforce or self.config.notify.notify_in_dry_run
                else []
            )
            if notifiers:
                dispatcher = Dispatcher()
            if backend is None:
                backend = (
                    MockBackend(load_scenario(self.mock), self.clock)
                    if self.mock
                    else real_backend()
                )
            collector = HostCollector()
            process_cpu = (
                ProcessCpuCollector(collect_uid=self.config.attribution.enabled)
                if (self.config.diagnosis.enabled or self.config.attribution.enabled)
                and not self.mock
                else None
            )
            diagnoser = Diagnoser(self.config)
            if use_signals:
                for signum in (signal.SIGINT, signal.SIGTERM):
                    handlers[signum] = signal.getsignal(signum)
                    signal.signal(signum, self._handle_signal)
            database.finish_idle(self.clock.time())  # Close at the last persisted observation.
            database.interrupt_notifications()  # Do not retry uncertain pre-crash delivery.
            database.recover_stop_actions(self.clock.time(), selected.name, selected.describe())
            if self.config.enforce:
                engine = Enforcement(
                    self.config,
                    selected,
                    database,
                    self.clock,
                    dispatcher,
                    notifiers,
                    self.worker,
                    can_dispatch=lambda: not self.stopping,
                )
            mode = "ENFORCING" if self.config.enforce else "DRY RUN"
            database.record_message(
                self.clock.time(), "ACTIVE", f"Daemon started in {mode}; startup grace reapplied"
            )
            next_cleanup = 0.0
            samples = 0
            failures = 0
            while not self.stopping and (max_samples is None or samples < max_samples):
                tick = self.clock.monotonic()
                wall = self.clock.time()
                controls = database.controls(wall, tick)
                if controls.cancelled:
                    detector.reset()
                    reason = (
                        "Clock jump detected; idle qualification reset"
                        if controls.clock_jump
                        else "Control request acknowledged; idle qualification reset"
                    )
                    database.record_message(wall, state, reason)
                if isinstance(backend, MockBackend):
                    batch = backend.batch()
                else:
                    reading = backend.sample(wall)
                    host = collector.collect(
                        wall, tick, bool(self.config.detection.keepalive_processes)
                    )
                    batch = SampleBatch(
                        wall,
                        reading.samples,
                        host.sample,
                        reading.expected_uuids,
                        reading.errors,
                        host.process_visibility and reading.process_visibility,
                        host.valid,
                        bool(reading.samples) and not reading.errors,
                        {"host_visibility": "physical-host coverage unverified"},
                    )
                batch = replace(
                    batch,
                    metadata={
                        **batch.metadata,
                        **{
                            f"idle:{g.uuid}": str(
                                g.util_gpu <= self.config.detection.gpu_util_threshold
                                and g.util_mem <= self.config.detection.mem_util_threshold
                            ).lower()
                            for g in batch.gpus
                        },
                    },
                )
                result = detector.update(batch, tick, paused=wall < controls.pause_until)
                price = catalog.resolve(
                    [g.name for g in batch.gpus], provider, self.price, self.config.price_per_hour
                )
                database.advance_idle(
                    wall,
                    tick,
                    result.known
                    and (
                        engine is None
                        or (
                            engine.check.success
                            and inventory_check(
                                [g.uuid for g in batch.gpus],
                                engine.check.gpu_count,
                                self.config.action.full_machine_gpu_uuids,
                            )[0]
                        )
                    ),
                    self.config.detection.sample_interval,
                )
                checkpoint = database.observed_idle_until()
                if engine is not None:
                    engine.tick(
                        result,
                        [g.uuid for g in batch.gpus],
                        price,
                        controls.cancelled,
                        sampled_at=tick,
                    )
                    state = engine.state.value
                    if engine.reset_required:
                        detector.reset()
                else:
                    event = policy.update(result, wall)
                    state = policy.state.value
                    if event is not None:
                        database.record_transition(
                            event,
                            price,
                            cancel_window=self.config.action.cancel_window,
                            savings_cap_hours=self.config.savings_cap_hours,
                            end_at=checkpoint,
                        )
                if dispatcher is not None:
                    self._drain_notifications(database, dispatcher, state)
                    idle = database.current_idle() if engine is None and state == "IDLE" else None
                    if idle is not None:
                        for notifier in notifiers:
                            attempt = database.claim_notification(
                                int(str(idle["id"])),
                                notifier.name,
                                wall,
                                self.config.notify.cooldown,
                            )
                            if attempt is not None:
                                qualified = max(0.0, wall - float(str(idle["start"])))
                                message = idle_message(
                                    price,
                                    result.idle_seconds / 60,
                                    qualified,
                                    self.config.action.cancel_window,
                                )
                                dispatcher.submit(attempt, notifier, message)
                    self._drain_notifications(database, dispatcher, state)
                if batch.errors and failures == 0:
                    database.record_message(
                        wall,
                        state,
                        "GPU telemetry unavailable; unknown is active; retrying with backoff",
                    )
                if not batch.errors and failures:
                    database.record_message(wall, state, "GPU telemetry recovered")
                failures = min(failures + 1, 6) if batch.errors else 0
                database.add_sample(batch, result, state)
                # Observation-only: detector/policy consume the original batch.
                # Diagnosis cannot provide eligibility or request an action.
                diagnostic_batch = batch
                if process_cpu is not None:
                    diagnostic_batch = replace(batch, gpus=process_cpu.collect(batch.gpus, tick))
                diagnosis_inventory = isinstance(backend, MockBackend) or (
                    (engine is None or engine.check.success)
                    and inventory_check(
                        [g.uuid for g in batch.gpus],
                        engine.check.gpu_count if engine else None,
                        self.config.action.full_machine_gpu_uuids,
                    )[0]
                )
                window = diagnoser.update(
                    diagnostic_batch, tick, price, inventory_verified=diagnosis_inventory
                )
                if window is not None and diagnoser.completed_quote is not None:
                    database.record_diagnosis(diagnosis_session, window, diagnoser.completed_quote)
                attributed = attributor.update(diagnostic_batch, tick)
                if attributed:
                    database.record_attribution(diagnosis_session, attributed)
                today = build_report(
                    database, "today", now=wall, include_findings=False, include_attribution=False
                )
                status: dict[str, object] = {
                    "pid": os.getpid(),
                    "ts": wall,
                    "monitor_running": True,
                    "sample_interval": self.config.detection.sample_interval,
                    "mode": mode,
                    "state": state,
                    "backend": type(backend).__name__,
                    "provider": provider,
                    "provider_setting": self.config.provider,
                    "price_per_hour": None if price.hourly is None else str(price.hourly),
                    "price_quote": price.to_dict(),
                    "today_estimated_waste_dollars": today["estimated_waste_dollars"],
                    "today_priced_waste_subtotal_dollars": today["priced_waste_subtotal_dollars"],
                    "today_unpriced_idle_seconds": today["unpriced_idle_seconds"],
                    "pause_until": controls.pause_until,
                    "reason": f"Enforcement blocked: {engine.blocked_reason}"
                    if engine and engine.blocked_reason
                    else result.reason,
                    "idle_minutes": result.idle_seconds / 60,
                    "network_mbps": result.net_mbps,
                    "known": result.known,
                    "gpus": [
                        {
                            "index": g.index,
                            "uuid": g.uuid,
                            "name": g.name,
                            "util_gpu": g.util_gpu,
                            "util_mem": g.util_mem,
                            "mem_used_mb": g.mem_used_mb,
                        }
                        for g in batch.gpus
                    ],
                    "seconds_until_idle": max(
                        0, self.config.detection.idle_window - result.idle_seconds
                    ),
                    "process_visibility": batch.process_visibility,
                    "full_host_visibility": engine.blocked_reason or "assigned inventory verified"
                    if engine
                    else ("mock" if self.mock else "unverified"),
                    "provider_description": selected.describe(),
                    "enforcement_blocked_reason": engine.blocked_reason if engine else None,
                    "seconds_until_stop": max(0, engine.policy.deadline - self.clock.monotonic())
                    if engine and engine.policy.deadline is not None
                    else None,
                    "stop_attempts": engine.policy.attempts if engine else 0,
                }
                database.write_status(status)
                if tick >= next_cleanup:
                    database.cleanup(wall - self.config.storage.retention_days * 86400)
                    next_cleanup = tick + 86400
                samples += 1
                delay = self.config.detection.sample_interval
                if engine is not None and (
                    engine.state in {State.WARNING, State.PRE_STOP_HOOK, State.STOPPING}
                    or engine.hook is not None
                ):
                    delay = min(delay, 1.0)
                if failures and not (engine is not None and engine.hook is not None):
                    delay = max(delay, min(60.0, 2.0**failures))
                # Short slices keep signals responsive without a busy loop.
                deadline = tick + delay
                while not self.stopping and self.clock.monotonic() < deadline:
                    self.clock.sleep(min(1.0, deadline - self.clock.monotonic()))
        finally:
            try:
                if database is not None:
                    try:
                        if engine is not None:
                            engine.close()
                        if dispatcher is not None:
                            dispatcher.close()
                            self._drain_notifications(database, dispatcher, state)
                        database.interrupt_notifications()
                        database.finish_idle(self.clock.time())
                        database.record_attribution(diagnosis_session, attributor.finish())
                        database.mark_monitor_stopped()
                        database.record_message(
                            self.clock.time(),
                            state,
                            "Daemon stopped; machine unchanged by monitor shutdown",
                        )
                    finally:
                        database.close()
            finally:
                try:
                    if selected is not None:
                        close_provider(selected)
                    if backend is not None:
                        backend.close()
                finally:
                    for signum, handler in handlers.items():
                        signal.signal(signum, handler)
                    lock.release()

    def _drain_notifications(self, database: Storage, dispatcher: Dispatcher, state: str) -> None:
        for delivery in dispatcher.drain():
            database.finish_notification(delivery.attempt_id, delivery.success, delivery.detail)
            database.record_message(
                self.clock.time(),
                state,
                f"Notification {delivery.channel}: {delivery.detail}; monitoring continues",
            )

    def _handle_signal(self, signum: int, frame: object) -> None:
        self.stopping = True


def spawn(
    home: Path,
    mock: str | None,
    price: float | None = None,
    enforce: bool = False,
    terminate_ack: bool = False,
) -> subprocess.Popen[bytes]:
    home.mkdir(parents=True, exist_ok=True, mode=0o700)
    args = [sys.executable, "-m", "idlestop", "start", "--foreground", "--home", str(home)]
    if mock:
        args += ["--mock", mock]
    if price is not None:
        args += ["--price", str(price)]
    if enforce:
        args += ["--enforce"]
    if terminate_ack:
        args += ["--i-understand-terminate-deletes-data"]
    with (home / "daemon.log").open("ab") as stream:
        return subprocess.Popen(
            args,
            stdin=subprocess.DEVNULL,
            stdout=stream,
            stderr=stream,
            start_new_session=True,
            close_fds=True,
        )


def run_foreground(home: Path, mock: str | None = None) -> None:
    Daemon(home, load_config(home), mock=mock).run()
