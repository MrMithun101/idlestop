"""Bounded read-only CSV fallback, used ONLY when NVML initialization fails."""

from __future__ import annotations

import csv
import io
import shutil
import subprocess
from dataclasses import replace

from idlestop.gpu.base import BackendUnavailable, GpuProcess, GpuReading, GpuSample
from idlestop.host import process_identity

# Selective query and CSV flags, verified 2026-12-06:
# https://docs.nvidia.com/deploy/nvidia-smi/index.html#selective-query-options
# Field names additionally validated using `nvidia-smi --help-query-gpu` on a real GPU
# in the manual checklist; unavailable/malformed fields are never coerced to zero.
FIELDS = "index,uuid,name,utilization.gpu,utilization.memory,memory.used,memory.total,power.draw"


def _query(executable: str, query: str) -> str:
    result = subprocess.run(
        [executable, query, "--format=csv,noheader,nounits"],
        capture_output=True,
        text=True,
        timeout=3,
        check=True,
    )
    return result.stdout


def parse_samples(output: str, ts: float) -> list[GpuSample]:
    samples = []
    for row in csv.reader(io.StringIO(output), skipinitialspace=True):
        if not row:
            continue
        if len(row) != 8:
            raise ValueError("Unexpected nvidia-smi CSV field count")
        index, uuid, name, gpu, mem, used, total, power = [v.strip() for v in row]
        watts = None if power in ("N/A", "[N/A]", "[Not Supported]") else float(power)
        samples.append(
            GpuSample(
                ts,
                int(index),
                uuid,
                name,
                int(gpu),
                int(mem),
                int(float(used)),
                int(float(total)),
                watts,
                [],
            )
        )
    return samples


class SmiBackend:
    def __init__(self) -> None:
        executable = shutil.which("nvidia-smi")
        if executable is None:
            raise BackendUnavailable("NVML unavailable and nvidia-smi not found")
        self.executable = executable
        self.expected: frozenset[str] = frozenset()

    def sample(self, ts: float) -> GpuReading:
        try:
            samples = parse_samples(_query(self.executable, f"--query-gpu={FIELDS}"), ts)
            current = frozenset(g.uuid for g in samples)
            errors = (
                () if not self.expected or current == self.expected else ("GPU inventory changed",)
            )
            self.expected = self.expected | current
            visible = True
            processes: dict[str, list[GpuProcess]] = {}
            try:
                raw = _query(self.executable, "--query-compute-apps=gpu_uuid,pid,used_gpu_memory")
                for uuid, pid, memory in csv.reader(io.StringIO(raw), skipinitialspace=True):
                    command, user = process_identity(int(pid))
                    visible = visible and command is not None
                    memory = memory.strip()
                    used = None if memory in ("N/A", "[N/A]") else int(float(memory))
                    processes.setdefault(uuid.strip(), []).append(
                        GpuProcess(int(pid), command, user, used)
                    )
            except (OSError, subprocess.SubprocessError, ValueError):
                visible = False
            # compute-apps does not establish a complete graphics/compute owner set.
            samples = [
                replace(g, processes=processes.get(g.uuid, []), processes_complete=False)
                for g in samples
            ]
            return GpuReading(samples, self.expected, errors, visible)
        except (OSError, subprocess.SubprocessError, ValueError):
            return GpuReading([], self.expected, ("nvidia-smi query failed; will retry",), False)

    def close(self) -> None:
        pass
