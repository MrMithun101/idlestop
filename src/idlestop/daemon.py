"""Rootless dry-run monitor with local costs and explicitly configured notifications."""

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

from idlestop.clock import Clock, RealClock
from idlestop.config import Config, load_config
from idlestop.cost import PriceCatalog, local_provider
from idlestop.detector import Detector
from idlestop.gpu.base import GpuBackend, SampleBatch
from idlestop.gpu.mock import MockBackend, load_scenario
from idlestop.gpu.select import real_backend
from idlestop.host import HostCollector
from idlestop.notify.base import Dispatcher, configured, idle_message
from idlestop.policy import DryRunPolicy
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


def validate_dry_run(config: Config, enforce: bool = False) -> None:
    if enforce or config.enforce or config.action.mode == "terminate":
        raise ValueError(
            "Enforce/terminate is unavailable in Phase 2. Set enforce: false and mode: stop."
        )


class Daemon:
    def __init__(
        self,
        home: Path,
        config: Config,
        clock: Clock | None = None,
        mock: str | None = None,
        backend: GpuBackend | None = None,
        price: float | None = None,
    ) -> None:
        validate_dry_run(config)
        self.home = home
        self.config = config
        self.clock = clock or RealClock()
        self.mock = mock
        self.backend = backend
        self.stopping = False
        self.price = price

    def run(self, max_samples: int | None = None, use_signals: bool = True) -> None:
        lock = ProcessLock(self.home)
        lock.acquire()
        database: Storage | None = None
        dispatcher: Dispatcher | None = None
        state = "ACTIVE"
        backend: GpuBackend | None = self.backend
        handlers: dict[signal.Signals, int | Callable[[int, Optional[FrameType]], Any] | None] = {}
        try:
            database = Storage(self.home)
            started = self.clock.monotonic()
            detector = Detector(self.config.detection, started)
            policy = DryRunPolicy()
            catalog = PriceCatalog.bundled()
            provider = local_provider(self.config.provider)
            notifiers = (
                configured(self.config.notify) if self.config.notify.notify_in_dry_run else []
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
            if use_signals:
                for signum in (signal.SIGINT, signal.SIGTERM):
                    handlers[signum] = signal.getsignal(signum)
                    signal.signal(signum, self._handle_signal)
            database.finish_idle(self.clock.time())  # Close at the last persisted observation.
            database.interrupt_notifications()  # Do not retry uncertain pre-crash delivery.
            database.record_message(
                self.clock.time(), "ACTIVE", "Daemon started in DRY RUN; startup grace reapplied"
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
                    database.record_message(wall, policy.state.value, reason)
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
                    wall, tick, result.known, self.config.detection.sample_interval
                )
                checkpoint = database.observed_idle_until()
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
                    idle = database.current_idle() if state == "IDLE" else None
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
                        policy.state.value,
                        "GPU telemetry unavailable; unknown is active; retrying with backoff",
                    )
                if not batch.errors and failures:
                    database.record_message(wall, policy.state.value, "GPU telemetry recovered")
                failures = min(failures + 1, 6) if batch.errors else 0
                database.add_sample(batch, result, policy.state.value)
                today = build_report(database, "today", now=wall)
                status: dict[str, object] = {
                    "pid": os.getpid(),
                    "ts": wall,
                    "mode": "DRY RUN",
                    "state": policy.state.value,
                    "backend": type(backend).__name__,
                    "provider": provider,
                    "provider_setting": self.config.provider,
                    "price_per_hour": None if price.hourly is None else str(price.hourly),
                    "price_quote": price.to_dict(),
                    "today_estimated_waste_dollars": today["estimated_waste_dollars"],
                    "today_priced_waste_subtotal_dollars": today["priced_waste_subtotal_dollars"],
                    "today_unpriced_idle_seconds": today["unpriced_idle_seconds"],
                    "pause_until": controls.pause_until,
                    "reason": result.reason,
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
                    "full_host_visibility": "mock" if self.mock else "unverified",
                }
                database.write_status(status)
                if tick >= next_cleanup:
                    database.cleanup(wall - self.config.storage.retention_days * 86400)
                    next_cleanup = tick + 86400
                samples += 1
                delay = self.config.detection.sample_interval
                if failures:
                    delay = max(delay, min(60.0, 2.0**failures))
                # Short slices keep signals responsive without a busy loop.
                deadline = tick + delay
                while not self.stopping and self.clock.monotonic() < deadline:
                    self.clock.sleep(min(1.0, deadline - self.clock.monotonic()))
        finally:
            try:
                if database is not None:
                    try:
                        if dispatcher is not None:
                            dispatcher.close()
                            self._drain_notifications(database, dispatcher, state)
                        database.interrupt_notifications()
                        database.finish_idle(self.clock.time())
                        database.record_message(
                            self.clock.time(), state, "Daemon stopped; machine unchanged"
                        )
                    finally:
                        database.close()
            finally:
                try:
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


def spawn(home: Path, mock: str | None, price: float | None = None) -> subprocess.Popen[bytes]:
    home.mkdir(parents=True, exist_ok=True, mode=0o700)
    args = [sys.executable, "-m", "idlestop", "start", "--foreground", "--home", str(home)]
    if mock:
        args += ["--mock", mock]
    if price is not None:
        args += ["--price", str(price)]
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
