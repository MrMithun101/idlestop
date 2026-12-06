"""Linux /proc collection with no psutil, HTTP, privileged calls, or shell parsing."""

from __future__ import annotations

import pwd
from dataclasses import dataclass
from pathlib import Path

from idlestop.gpu.base import HostSample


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
