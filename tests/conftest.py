from dataclasses import replace

import pytest

from idlestop.gpu.base import GpuSample, HostSample, SampleBatch


@pytest.fixture
def batch():
    def make(t, gpu=0, mem=0, rx=0, tx=0, **changes):
        sample = GpuSample(t, 0, "GPU-0", "test GPU", gpu, mem, 0, 81920, None, [])
        host = HostSample(t, rx * 1_000_000, tx * 1_000_000, 0, [])
        return replace(
            SampleBatch(t, [sample], host, frozenset({"GPU-0"}), inventory_complete=True), **changes
        )

    return make
