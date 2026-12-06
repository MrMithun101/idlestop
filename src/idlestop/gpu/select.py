"""Backend selection never changes source on a mid-run sampling failure."""

from idlestop.gpu.base import BackendUnavailable, GpuBackend
from idlestop.gpu.nvml import NvmlBackend
from idlestop.gpu.smi import SmiBackend


def real_backend() -> GpuBackend:
    try:
        return NvmlBackend()
    except BackendUnavailable:
        return SmiBackend()
