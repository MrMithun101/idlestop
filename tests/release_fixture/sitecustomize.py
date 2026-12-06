"""Explicit release acceptance fixtures, never installed in the runtime wheel.

Only synthetic GPU/provider prerequisites are replaced. The README commands,
installed CLI, host sampling, daemon processes, config, SQLite and controls run
normally. Any attempted provider action or outgoing socket fails the check.
"""

import os
import socket
from pathlib import Path

if os.environ.get("IDLESTOP_RELEASE_FIXTURES") != "synthetic-only":
    raise RuntimeError("Release fixture requires explicit opt-in")

import idlestop.cli
import idlestop.daemon
from idlestop.gpu.base import GpuReading, GpuSample
from idlestop.providers.base import CheckResult, NoProvider


def blocked_connect(*args, **kwargs):
    raise RuntimeError("External networking forbidden in release fixture")


socket.socket.connect = blocked_connect
socket.socket.connect_ex = blocked_connect
socket.create_connection = blocked_connect


class SyntheticGpu:
    def sample(self, ts):
        return GpuReading(
            [
                GpuSample(
                    ts,
                    0,
                    "GPU-release-synthetic",
                    "NVIDIA A100-SXM4-80GB",
                    90,
                    60,
                    12000,
                    81920,
                    150.0,
                    [],
                )
            ],
            frozenset({"GPU-release-synthetic"}),
        )

    def close(self):
        pass


class SyntheticProvider:
    def __init__(self, name):
        self.name = name

    def detect(self):
        return True

    def describe(self):
        return f"SYNTHETIC {self.name} prerequisite fixture; no cloud calls"

    def check_credentials(self):
        return CheckResult(True, "synthetic_only_not_real_permissions", gpu_count=1)

    def stop(self, dry=False):
        Path(os.environ["IDLESTOP_RELEASE_ACTION_SENTINEL"]).touch()
        raise RuntimeError("No provider action, including NOOP, belongs in this quickstart")


def select(config):
    name = config.provider
    if name == "auto":
        name = "runpod" if os.environ.get("RUNPOD_POD_ID") else "none"
    return NoProvider() if name == "none" else SyntheticProvider(name)


idlestop.cli.real_backend = SyntheticGpu
idlestop.daemon.real_backend = SyntheticGpu
idlestop.cli.select_provider = select
idlestop.daemon.select_provider = select
