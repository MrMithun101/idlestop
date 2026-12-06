from dataclasses import replace

import pytest

from idlestop.gpu.base import GpuProcess
from idlestop.host import ProcessCpuCollector, host_pid_view, program_category


def host_view(root, **changes):
    directory = root / "2"
    directory.mkdir(exist_ok=True)
    fields = {"Name": "kthreadd", "Pid": "2", "Kthread": "1", **changes}
    (directory / "status").write_text("\n".join(f"{k}:\t{v}" for k, v in fields.items()))


def process(root, pid=123, ticks=100, start=42, name="python3.12"):
    directory = root / str(pid)
    directory.mkdir(exist_ok=True)
    fields = ["S", *["0"] * 49]
    fields[11] = str(ticks - 10)
    fields[12] = "10"
    fields[19] = str(start)
    (directory / "stat").write_text(f"{pid} (name with ) spaces) " + " ".join(fields))
    (directory / "comm").write_text(name + "\n")


def owners(batch, count=1):
    return [
        replace(batch(0).gpus[0], processes=[GpuProcess(p, "secret argv", "private", 20480)])
        for p in range(123, 123 + count)
    ]


def test_owner_cpu_one_core_units_multithreading_and_no_arguments(tmp_path, batch):
    host_view(tmp_path)
    process(tmp_path)
    collector = ProcessCpuCollector(tmp_path, 100)
    assert collector.collect(owners(batch), 0)[0].processes[0].cpu_percent is None
    process(tmp_path, ticks=2600)
    p = collector.collect(owners(batch), 10)[0].processes[0]
    assert p.cpu_percent == 250  # 2.5 cores; never normalize to machine CPU count.
    assert p.start_time_ticks == 42 and p.program == "python"
    assert p.name == "secret argv"  # Existing live sample untouched; diagnosis won't save it.
    assert len(collector.previous) == 1
    collector.collect([], 20)
    assert not collector.previous


@pytest.mark.parametrize("change", [{"Name": "python"}, {"Kthread": "0"}, {"Pid": "3"}])
def test_pid_namespace_collision_never_correlates_cpu(tmp_path, batch, change):
    host_view(tmp_path, **change)
    process(tmp_path, ticks=10000)
    collector = ProcessCpuCollector(tmp_path, 100)
    for tick in (0, 10):
        p = collector.collect(owners(batch), tick)[0].processes[0]
        assert p.cpu_percent is p.start_time_ticks is p.program is None
    assert not host_pid_view(tmp_path)


def test_missing_host_marker_malformed_denied_and_bounded_reads(tmp_path, batch, monkeypatch):
    collector = ProcessCpuCollector(tmp_path, 100)
    assert not host_pid_view(tmp_path)
    host_view(tmp_path)
    process(tmp_path)
    (tmp_path / "123/stat").write_text("bad")
    assert collector.collect(owners(batch), 0)[0].processes[0].cpu_percent is None
    (tmp_path / "123/stat").write_bytes(b"a" * 4097)
    assert collector.collect(owners(batch), 1)[0].processes[0].start_time_ticks is None
    (tmp_path / "2/status").write_bytes(b"x" * 16385)
    assert not host_pid_view(tmp_path)
    host_view(tmp_path)
    process(tmp_path)
    original = type(tmp_path).open

    def denied(path, *args, **kwargs):
        if path.name == "stat":
            raise PermissionError("synthetic private detail")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(type(tmp_path), "open", denied)
    assert collector.collect(owners(batch), 2)[0].processes[0].start_time_ticks is None


def test_reuse_counter_reset_nonpositive_time_and_owner_bound(tmp_path, batch):
    host_view(tmp_path)
    collector = ProcessCpuCollector(tmp_path, 100)
    for tick, ticks, start in [(0, 100, 42), (10, 2000, 99), (10, 3000, 99), (20, 10, 99)]:
        process(tmp_path, ticks=ticks, start=start)
        assert collector.collect(owners(batch), tick)[0].processes[0].cpu_percent is None
    assert all(
        p.cpu_percent is None
        for g in collector.collect(owners(batch, 129), 30)
        for p in g.processes
    )
    assert not collector.previous


def test_reuse_during_collection_and_disappearing_owner(tmp_path, batch, monkeypatch):
    import idlestop.host as module

    host_view(tmp_path)
    process(tmp_path)
    original = module._bounded_text

    def reused(path, limit=16384):
        value = original(path, limit)
        if path.name == "comm":
            process(tmp_path, start=99)
        return value

    monkeypatch.setattr(module, "_bounded_text", reused)
    collector = ProcessCpuCollector(tmp_path, 100)
    assert collector.collect(owners(batch), 0)[0].processes[0].start_time_ticks is None
    monkeypatch.setattr(module, "_bounded_text", original)
    (tmp_path / "123/stat").unlink()
    assert collector.collect(owners(batch), 10)[0].processes[0].cpu_percent is None


@pytest.mark.parametrize(
    "name,expected",
    [
        (None, None),
        ("", None),
        ("/usr/bin/python3.12 secret", "python"),
        ("jupyter-lab", "jupyter"),
        ("torchrun", "training launcher"),
        ("PRIVATE_TOKEN", None),
    ],
)
def test_only_fixed_program_categories(name, expected):
    assert program_category(name) == expected


def uid_view(root, mapping="0 0 4294967295"):
    (root / "self").mkdir(exist_ok=True)
    (root / "self/uid_map").write_text(mapping + "\n")


def test_opt_in_effective_uid_uses_status_and_not_proc_directory_owner(tmp_path, batch):
    host_view(tmp_path)
    uid_view(tmp_path)
    process(tmp_path)
    (tmp_path / "123/status").write_text("Uid:\t1000\t2000\t3000\t4000\n")
    p = (
        ProcessCpuCollector(tmp_path, 100, collect_uid=True)
        .collect(owners(batch), 0)[0]
        .processes[0]
    )
    assert p.uid == 2000 and p.start_time_ticks == 42
    assert ProcessCpuCollector(tmp_path, 100).collect(owners(batch), 0)[0].processes[0].uid is None


@pytest.mark.parametrize(
    "mapping,status",
    [
        ("0 1000 1", "Uid: 1000 2000 3000 4000"),
        ("0 0 4294967295", "Uid: 1 2 3"),
        ("0 0 4294967295", "Uid: 1 -2 3 4"),
        ("0 0 4294967295", "Uid: 1 4294967295 3 4"),
        ("0 0 4294967295", "Uid: private malformed details"),
    ],
)
def test_unverified_uid_mapping_and_bad_status_stay_unknown(tmp_path, batch, mapping, status):
    host_view(tmp_path)
    uid_view(tmp_path, mapping)
    process(tmp_path)
    (tmp_path / "123/status").write_text(status)
    p = (
        ProcessCpuCollector(tmp_path, 100, collect_uid=True)
        .collect(owners(batch), 0)[0]
        .processes[0]
    )
    assert p.uid is None


def test_uid_change_during_read_withholds_identity(tmp_path, batch, monkeypatch):
    host_view(tmp_path)
    uid_view(tmp_path)
    process(tmp_path)
    collector = ProcessCpuCollector(tmp_path, 100, collect_uid=True)
    values = iter([1000, 2000])
    monkeypatch.setattr(collector, "_effective_uid", lambda directory: next(values))
    assert collector.collect(owners(batch), 0)[0].processes[0].uid is None


def test_default_does_not_read_uid_namespace_or_process_uids(tmp_path, batch, monkeypatch):
    import idlestop.host as module

    host_view(tmp_path)
    process(tmp_path)
    original = module._bounded_text

    def guarded(path, limit=16384):
        assert path.name != "uid_map" and path != tmp_path / "123/status"
        return original(path, limit)

    monkeypatch.setattr(module, "_bounded_text", guarded)
    assert ProcessCpuCollector(tmp_path, 100).collect(owners(batch), 0)[0].processes[0].uid is None
