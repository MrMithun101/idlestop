from dataclasses import replace

import pytest

from idlestop.gpu.base import GpuSample, HostSample, SampleBatch
from idlestop.providers.base import CheckResult, StopResult


@pytest.fixture
def inline_worker():
    class InlineWorker:
        def __init__(self):
            self.kind = None
            self.result = None

        def submit(self, kind, work):
            assert self.kind is None
            self.kind = kind
            self.result = (kind, work())
            return True

        def poll(self):
            result, self.result = self.result, None
            if result is not None:
                self.kind = None
            return result

        def cancel(self):
            pass

        def close(self):
            pass

    return InlineWorker


@pytest.fixture
def fake_provider():
    class SyntheticProvider:
        name = "runpod"

        def __init__(self):
            self.checks = 0
            self.stops = []
            self.count = 1
            self.result = StopResult(True, "synthetic_accepted")

        def detect(self):
            return True

        def describe(self):
            return "Synthetic local test pod"

        def check_credentials(self):
            self.checks += 1
            return CheckResult(True, "synthetic_check", self.count)

        def stop(self, dry=False):
            self.stops.append(dry)
            return self.result

    return SyntheticProvider


@pytest.fixture
def batch():
    def make(t, gpu=0, mem=0, rx=0, tx=0, **changes):
        sample = GpuSample(t, 0, "GPU-0", "test GPU", gpu, mem, 0, 81920, None, [])
        host = HostSample(t, rx * 1_000_000, tx * 1_000_000, 0, [])
        return replace(
            SampleBatch(t, [sample], host, frozenset({"GPU-0"}), inventory_complete=True), **changes
        )

    return make
