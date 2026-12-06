import subprocess
from types import SimpleNamespace

import pytest

from idlestop.gpu.base import BackendUnavailable
from idlestop.gpu.nvml import NvmlBackend
from idlestop.gpu.select import real_backend
from idlestop.gpu.smi import SmiBackend, parse_samples
from idlestop.host import HostCollector, process_identity


class Binding:
    NVML_VALUE_NOT_AVAILABLE = 2**64 - 1

    def __init__(self):
        self.failed = False
        self.count = 1

    def nvmlInit(self):
        pass

    def nvmlShutdown(self):
        pass

    def nvmlDeviceGetCount(self):
        return self.count

    def nvmlDeviceGetHandleByIndex(self, index):
        return index

    def nvmlDeviceGetUUID(self, handle):
        return f"GPU-{handle}".encode()

    def nvmlDeviceGetUtilizationRates(self, handle):
        if self.failed:
            raise RuntimeError("driver failure with private error text")
        return SimpleNamespace(gpu=0, memory=0)

    def nvmlDeviceGetMemoryInfo(self, handle):
        return SimpleNamespace(used=1024**3, total=80 * 1024**3)

    def nvmlDeviceGetName(self, handle):
        return b"NVIDIA test"

    def nvmlDeviceGetPowerUsage(self, handle):
        raise RuntimeError("unsupported")

    def nvmlDeviceGetComputeRunningProcesses(self, handle):
        return [SimpleNamespace(pid=99999999, usedGpuMemory=self.NVML_VALUE_NOT_AVAILABLE)]

    def nvmlDeviceGetGraphicsRunningProcesses(self, handle):
        raise RuntimeError("unsupported")


def test_nvml_container_pid_and_mid_run_errors():
    binding = Binding()
    backend = NvmlBackend(binding)
    reading = backend.sample(100)
    assert not reading.errors and reading.samples[0].power_w is None
    assert reading.samples[0].mem_used_mb == 1024
    process = reading.samples[0].processes[0]
    assert process.name is None and process.user is None and process.mem_used_mb is None
    assert not reading.process_visibility
    assert not reading.samples[0].processes_complete
    binding.failed = True
    reading = backend.sample(110)
    assert not reading.samples and reading.errors
    assert "private error text" not in str(reading)
    binding.failed = False
    assert not backend.sample(120).errors
    binding.count = 0
    assert backend.sample(130).errors
    backend.close()


def test_nvml_supported_fields_and_inventory_changes(monkeypatch):
    binding = Binding()
    binding.nvmlDeviceGetPowerUsage = lambda h: 150000
    binding.nvmlDeviceGetGraphicsRunningProcesses = lambda h: []
    binding.nvmlDeviceGetComputeRunningProcesses = lambda h: [
        SimpleNamespace(pid=12, usedGpuMemory=1048576)
    ]
    monkeypatch.setattr(
        "idlestop.gpu.nvml.process_identity", lambda pid: ("python train.py", "alice")
    )
    backend = NvmlBackend(binding)
    reading = backend.sample(100)
    assert reading.process_visibility and reading.samples[0].power_w == 150
    assert reading.samples[0].processes_complete
    assert reading.samples[0].processes[0].mem_used_mb == 1
    binding.count = 2
    assert "inventory" in str(backend.sample(110).errors)
    binding.nvmlShutdown = lambda: (_ for _ in ()).throw(RuntimeError())
    backend.close()  # shutdown errors must not mask cleanup


def test_selection_fallback_only_at_initialization(monkeypatch):
    monkeypatch.setattr(
        "idlestop.gpu.select.NvmlBackend",
        lambda: (_ for _ in ()).throw(BackendUnavailable("NVML init failed")),
    )
    sentinel = object()
    monkeypatch.setattr("idlestop.gpu.select.SmiBackend", lambda: sentinel)
    assert real_backend() is sentinel
    with pytest.raises(BackendUnavailable):
        NvmlBackend(SimpleNamespace(nvmlInit=lambda: (_ for _ in ()).throw(OSError())))
    with pytest.raises(BackendUnavailable):
        NvmlBackend(SimpleNamespace(nvmlInit=lambda: (_ for _ in ()).throw(RuntimeError())))


def test_smi_csv_units_quotes_and_unknown():
    sample = parse_samples('0, GPU-0, "NVIDIA, test", 5, 2, 20480, 81920, [N/A]\n', 123)[0]
    assert sample.ts == 123 and sample.name == "NVIDIA, test" and sample.power_w is None
    assert sample.mem_used_mb == 20480
    assert parse_samples("\n0,GPU-0,test,0,0,0,80000,34.5\n", 123)[0].power_w == 34.5
    for raw in ("bad,fields", "0,GPU-0,test,N/A,0,0,80000,20"):
        with pytest.raises(ValueError):
            parse_samples(raw, 0)


def test_smi_sample_query_failure_and_inventory(monkeypatch):
    monkeypatch.setattr("idlestop.gpu.smi.shutil.which", lambda name: "/usr/bin/nvidia-smi")
    outputs = ["0,GPU-0,test,0,0,0,80000,20", "GPU-0,99999999,[N/A]"]

    def query(*args):
        return outputs[0] if "query-gpu" in args[1] else outputs[1]

    monkeypatch.setattr("idlestop.gpu.smi._query", query)
    backend = SmiBackend()
    reading = backend.sample(100)
    assert reading.samples and not reading.process_visibility
    outputs[0] = "1,GPU-1,test,0,0,0,80000,20"
    assert backend.sample(110).errors
    outputs[0] = "bad"
    assert not backend.sample(120).samples
    backend.close()
    monkeypatch.setattr("idlestop.gpu.smi.shutil.which", lambda name: None)
    with pytest.raises(BackendUnavailable):
        SmiBackend()


def test_smi_command_is_bounded_and_read_only(monkeypatch):
    from idlestop.gpu.smi import _query

    def run(args, **kwargs):
        assert args == ["nvidia-smi", "--query-gpu=uuid", "--format=csv,noheader,nounits"]
        assert kwargs["timeout"] == 3 and kwargs["check"]
        return subprocess.CompletedProcess(args, 0, "GPU-0\n")

    monkeypatch.setattr(subprocess, "run", run)
    assert _query("nvidia-smi", "--query-gpu=uuid") == "GPU-0\n"


def write_proc(root, rx=100, tx=200, total=100, idle=50):
    (root / "net").mkdir(exist_ok=True)
    header = "header\nheader\n"
    (root / "net/dev").write_text(
        header
        + f" eth0: {rx} 0 0 0 0 0 0 0 {tx} 0 0 0 0 0 0 0\n"
        + "lo: 99999999 0 0 0 0 0 0 0 99999999 0 0 0 0 0 0 0\n"
    )
    (root / "stat").write_text(f"cpu {total - idle} 0 0 {idle} 0 0 0 0\n")


def test_proc_host_rates_cpu_reset_and_processes(tmp_path):
    write_proc(tmp_path)
    directory = tmp_path / "123"
    directory.mkdir()
    (directory / "cmdline").write_bytes(b"python\x00train.py\x00")
    collector = HostCollector(tmp_path, tmp_path / "sys")
    assert not collector.collect(0, 0).valid
    write_proc(tmp_path, rx=10_000_100, tx=20_000_200, total=200, idle=100)
    result = collector.collect(10, 10)
    assert result.valid and result.sample.cpu_percent == 50
    assert result.sample.net_rx_bytes_per_s == 1_000_000
    assert result.sample.net_tx_bytes_per_s == 2_000_000
    assert result.sample.process_cmdlines == ["python train.py"]
    assert process_identity(123, tmp_path)[0] == "python train.py"
    write_proc(tmp_path, rx=1, tx=1)
    assert not collector.collect(20, 20).valid
    (tmp_path / "stat").write_text("broken")
    assert not collector.collect(30, 30).valid
    assert process_identity(999, tmp_path) == (None, None)


def test_proc_skips_subordinate_interfaces(tmp_path):
    write_proc(tmp_path)
    interface = tmp_path / "sys/eth0"
    interface.mkdir(parents=True)
    (interface / "upper_bond0").touch()
    collector = HostCollector(tmp_path, tmp_path / "sys")
    assert collector._counters() == (0, 0, frozenset())
