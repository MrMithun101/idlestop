"""Linux /proc collection with no psutil, HTTP, privileged calls, or shell parsing."""

from __future__ import annotations

import os
import pwd
import re
from dataclasses import dataclass, replace
from pathlib import Path

from idlestop.gpu.base import GpuProcess, GpuSample, HostSample


def process_identity(pid: int, proc: Path = Path("/proc")) -> tuple[str | None, str | None]:
    """Host PIDs may be absent from a container namespace. Never guess."""
    directory = proc / str(pid)
    try:
        name = (
            directory.joinpath("cmdline")
            .read_bytes()
            .replace(b"\x00", b" ")
            .decode("utf-8", errors="replace")
            .strip()
            or None
        )
    except OSError:
        name = None
    try:
        user = pwd.getpwuid(directory.stat().st_uid).pw_name
    except (OSError, KeyError):
        user = None
    return name, user


@dataclass(frozen=True)
class HostReading:
    sample: HostSample | None
    valid: bool
    process_visibility: bool


class HostCollector:
    def __init__(self, proc: Path = Path("/proc"), sys_net: Path = Path("/sys/class/net")) -> None:
        self.proc = proc
        self.sys_net = sys_net
        self.previous: tuple[float, int, int, int, int, frozenset[str]] | None = None

    def _counters(self) -> tuple[int, int, frozenset[str]]:
        rx = tx = 0
        names: set[str] = set()
        for line in (self.proc / "net/dev").read_text().splitlines()[2:]:
            name, values = line.split(":", 1)
            name = name.strip()
            if name == "lo":
                continue
            interface = self.sys_net / name
            # Count top-level interfaces only: avoid bond/bridge/VLAN member duplication.
            if (interface / "master").exists() or any(interface.glob("upper_*")):
                continue
            counters = values.split()
            rx += int(counters[0])
            tx += int(counters[8])
            names.add(name)
        return rx, tx, frozenset(names)

    def collect(self, ts: float, monotonic: float, need_processes: bool = True) -> HostReading:
        try:
            rx, tx, interfaces = self._counters()
            cpu = [int(v) for v in (self.proc / "stat").read_text().splitlines()[0].split()[1:9]]
            total = sum(cpu)
            idle = cpu[3] + (cpu[4] if len(cpu) > 4 else 0)
        except (OSError, ValueError, IndexError):
            self.previous = None
            return HostReading(None, False, False)
        commands: list[str] = []
        visible = True
        if need_processes:
            try:
                for entry in self.proc.iterdir():
                    if not entry.name.isdigit():
                        continue
                    try:
                        command = (entry / "cmdline").read_bytes().replace(b"\x00", b" ")
                        commands.append(command.decode("utf-8", errors="replace").strip())
                    except FileNotFoundError:
                        continue  # A process exiting during the scan is normal.
                    except OSError:
                        visible = False
            except OSError:
                visible = False
        previous = self.previous
        self.previous = (monotonic, rx, tx, total, idle, interfaces)
        if previous is None:
            return HostReading(HostSample(ts, 0, 0, 0, commands), False, visible)
        then, old_rx, old_tx, old_total, old_idle, old_interfaces = previous
        dt = monotonic - then
        valid = (
            dt > 0
            and rx >= old_rx
            and tx >= old_tx
            and total > old_total
            and idle >= old_idle
            and interfaces == old_interfaces
        )
        if not valid:
            return HostReading(HostSample(ts, 0, 0, 0, commands), False, visible)
        cpu_percent = 100 * (1 - (idle - old_idle) / (total - old_total))
        return HostReading(
            HostSample(
                ts,
                (rx - old_rx) / dt,
                (tx - old_tx) / dt,
                max(0.0, min(100.0, cpu_percent)),
                commands,
            ),
            True,
            visible,
        )


# Kernel /proc field contracts and NVML PID-namespace limitation, checked 2026-12-06:
# https://docs.kernel.org/filesystems/proc.html
# https://github.com/NVIDIA/nvidia-docker/issues/1483
# https://raw.githubusercontent.com/torvalds/linux/v6.17/init/main.c
# rest_init creates kthreadd immediately after init in init_pid_ns. Seeing the
# genuine kernel thread at PID 2 is a conservative *positive* host-proc check.
# A missing/denied/older-kernel Kthread field never proves PID alignment.


def _bounded_text(path: Path, limit: int = 16384) -> str:
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("proc record exceeds bound")
    return raw.decode("utf-8", errors="strict")


def host_pid_view(proc: Path) -> bool:
    try:
        fields = dict(
            line.split(":", 1)
            for line in _bounded_text(proc / "2/status").splitlines()
            if ":" in line
        )
        return (
            fields.get("Name", "").strip() == "kthreadd"
            and fields.get("Pid", "").strip() == "2"
            and fields.get("Kthread", "").strip() == "1"
        )
    except (OSError, ValueError, UnicodeError):
        return False


def program_category(name: str | None) -> str | None:
    """Only fixed labels leave this boundary; arbitrary executable text never does."""
    if name is None:
        return None
    first = name.strip().split(maxsplit=1)
    command = first[0].rsplit("/", 1)[-1] if first else ""
    if re.fullmatch(r"python(?:\d+(?:\.\d+)*)?", command):
        return "python"
    if command in {"jupyter", "jupyter-lab", "jupyter-notebook", "ipykernel"}:
        return "jupyter"
    if command in {"torchrun", "accelerate"}:
        return "training launcher"
    return None


class ProcessCpuCollector:
    """Best-effort owner-only /proc deltas; no PID guessing or system CPU proxy."""

    def __init__(
        self,
        proc: Path = Path("/proc"),
        ticks_per_second: int | None = None,
        collect_uid: bool = False,
    ) -> None:
        self.proc = proc
        self.hz = os.sysconf("SC_CLK_TCK") if ticks_per_second is None else ticks_per_second
        self.previous: dict[int, tuple[float, int, int]] = {}
        self.collect_uid = collect_uid

    def _effective_uid(self, directory: Path) -> int | None:
        # https://docs.kernel.org/filesystems/proc.html (Uid: real/effective/saved/fs)
        # https://man7.org/linux/man-pages/man7/user_namespaces.7.html
        try:
            for line in _bounded_text(directory / "status").splitlines():
                if line.startswith("Uid:"):
                    values = [int(v) for v in line.split()[1:]]
                    if len(values) == 4 and all(0 <= v < 4294967295 for v in values):
                        return values[1]
        except (OSError, ValueError, UnicodeError):
            pass
        return None

    def collect(self, gpus: list[GpuSample], monotonic: float) -> list[GpuSample]:
        owners = {p.pid for g in gpus for p in g.processes}
        current: dict[int, tuple[float, int, int]] = {}
        evidence: dict[int, tuple[float | None, int, str | None, int | None]] = {}
        uid_view = False
        if self.collect_uid:
            try:
                uid_view = _bounded_text(self.proc / "self/uid_map").split() == [
                    "0",
                    "0",
                    "4294967295",
                ]
            except (OSError, ValueError, UnicodeError):
                pass
        # Bound owner work and cache size even on a shared machine. An incomplete
        # owner set produces no CPU diagnosis rather than a selective false claim.
        if len(owners) <= 128 and self.hz > 0 and host_pid_view(self.proc):
            for pid in owners:
                if pid <= 0:
                    continue
                try:
                    directory = self.proc / str(pid)
                    raw = _bounded_text(directory / "stat", 4096)
                    prefix, tail = raw.rsplit(")", 1)
                    if int(prefix.split("(", 1)[0]) != pid:
                        continue
                    fields = tail.split()  # Starts at field 3, state.
                    ticks = int(fields[11]) + int(fields[12])
                    start = int(fields[19])
                    if ticks < 0 or start < 0:
                        continue
                    # Read the short name, then verify the process was not reused.
                    name = _bounded_text(directory / "comm", 256).strip()
                    uid = self._effective_uid(directory) if uid_view else None
                    again = _bounded_text(directory / "stat", 4096).rsplit(")", 1)[1].split()
                    if int(again[19]) != start:
                        continue
                    if uid_view and uid != self._effective_uid(directory):
                        uid = None
                    current[pid] = (monotonic, ticks, start)
                    previous = self.previous.get(pid)
                    cpu = None
                    if previous is not None:
                        then, old_ticks, old_start = previous
                        dt = monotonic - then
                        if dt > 0 and old_start == start and ticks >= old_ticks:
                            cpu = 100 * (ticks - old_ticks) / self.hz / dt
                    evidence[pid] = (cpu, start, program_category(name), uid)
                except (OSError, ValueError, IndexError, UnicodeError):
                    continue
        self.previous = current

        def enrich(process: GpuProcess) -> GpuProcess:
            cpu, start, program, uid = evidence.get(process.pid, (None, None, None, None))
            return replace(
                process, cpu_percent=cpu, start_time_ticks=start, program=program, uid=uid
            )

        return [replace(g, processes=[enrich(p) for p in g.processes]) for g in gpus]
