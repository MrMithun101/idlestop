"""NVIDIA's official bindings, imported lazily so mock mode needs no driver."""

from __future__ import annotations

import importlib
from typing import Any

from idlestop.gpu.base import BackendUnavailable, GpuProcess, GpuReading, GpuSample
from idlestop.host import process_identity

# Official Python wrapper and API contracts (verified 2026-12-06):
# https://pypi.org/project/nvidia-ml-py/
# https://docs.nvidia.com/deploy/nvml-api/latest/api/group__nvmlDeviceQueries.html
# ctypes-based binding objects intentionally stay Any at this FFI boundary.


def _text(value: Any) -> str:
    return value.decode("utf-8", errors="replace") if isinstance(value, bytes) else str(value)


class NvmlBackend:
    def __init__(self, binding: Any = None) -> None:
        try:
            self.nvml = binding if binding is not None else importlib.import_module("pynvml")
            self.nvml.nvmlInit()
        except (ImportError, OSError) as error:
            raise BackendUnavailable(type(error).__name__) from None
        except Exception as error:
            # The wrapper's NVMLError subclasses are not importable before loading it.
            raise BackendUnavailable(type(error).__name__) from None
        self.expected: frozenset[str] = frozenset()

    def sample(self, ts: float) -> GpuReading:
        samples: list[GpuSample] = []
        errors: list[str] = []
        visible = True
        try:
            count = int(self.nvml.nvmlDeviceGetCount())
            current: set[str] = set()
            for index in range(count):
                handle = self.nvml.nvmlDeviceGetHandleByIndex(index)
                uuid = _text(self.nvml.nvmlDeviceGetUUID(handle))
                current.add(uuid)
                try:
                    util = self.nvml.nvmlDeviceGetUtilizationRates(handle)
                    memory = self.nvml.nvmlDeviceGetMemoryInfo(handle)
                    name = _text(self.nvml.nvmlDeviceGetName(handle))
                    try:
                        power = float(self.nvml.nvmlDeviceGetPowerUsage(handle)) / 1000
                    except Exception:
                        power = None  # Optional power cannot invalidate utilization.
                    processes: dict[int, GpuProcess] = {}
                    processes_complete = True
                    for query in (
                        "nvmlDeviceGetComputeRunningProcesses",
                        "nvmlDeviceGetGraphicsRunningProcesses",
                    ):
                        try:
                            for process in getattr(self.nvml, query)(handle):
                                pid = int(process.pid)
                                command, user = process_identity(pid)
                                if command is None:
                                    visible = False
                                used = int(process.usedGpuMemory)
                                available = used != int(self.nvml.NVML_VALUE_NOT_AVAILABLE)
                                processes[pid] = GpuProcess(
                                    pid, command, user, used // 1048576 if available else None
                                )
                        except Exception:
                            visible = False
                            processes_complete = False
                    samples.append(
                        GpuSample(
                            ts,
                            index,
                            uuid,
                            name,
                            int(util.gpu),
                            int(util.memory),
                            int(memory.used) // 1048576,
                            int(memory.total) // 1048576,
                            power,
                            list(processes.values()),
                            processes_complete,
                        )
                    )
                except Exception as error:
                    errors.append(f"GPU {index} collection failed ({type(error).__name__})")
            if self.expected and current != self.expected:
                errors.append("GPU inventory changed; restart after checking device visibility")
            self.expected = self.expected | frozenset(current)
        except Exception as error:
            errors.append(f"NVML collection failed ({type(error).__name__}); will retry")
        if not samples:
            errors.append("No usable GPU telemetry")
        return GpuReading(samples, self.expected, tuple(errors), visible)

    def close(self) -> None:
        try:
            self.nvml.nvmlShutdown()
        except Exception:
            pass
