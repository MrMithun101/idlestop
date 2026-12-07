from dataclasses import replace

import pytest

from idlestop.attribution import Attributor
from idlestop.config import Config
from idlestop.gpu.base import GpuProcess


def process(pid=1, uid=1000, memory=512, start=42):
    return GpuProcess(
        pid, "PRIVATE_ARGV", "PRIVATE_USERNAME", memory, start_time_ticks=start, uid=uid
    )


def sample(batch, ts, owners, **changes):
    b = batch(ts)
    return replace(b, gpus=[replace(b.gpus[0], mem_used_mb=20480, processes=owners, **changes)])


def engine(**changes):
    return Attributor(
        Config.model_validate({"attribution": {"enabled": True}, **changes}), "synthetic"
    )


def test_equal_process_shares_group_by_uid_and_memory_is_not_a_charge(batch):
    worker = engine()
    owners = [process(1, 1000), process(2, 1000), process(3, 2000)]
    output = []
    for t in range(0, 61, 10):
        output.extend(worker.update(sample(batch, t, owners), t))
    assert len(output) == 1 and worker.pending == {}
    row = output[0]
    shares = {s.uid: s for s in row.shares}
    assert shares[1000].gpu_seconds == pytest.approx(40)
    assert shares[2000].gpu_seconds == pytest.approx(20)
    assert shares[1000].known_memory_mib_seconds == 61440
    assert shares[1000].max_process_memory_mb == 512
    assert "PRIVATE" not in row.model_dump_json() and row.scope == "synthetic"
    assert row.start == 0 and row.end == 60


def test_unknown_identity_keeps_its_share_in_denominator(batch):
    worker = engine()
    owners = [process(1, 1000), process(2, None)]
    worker.update(sample(batch, 0, owners), 0)
    worker.update(sample(batch, 10, owners), 10)
    row = worker.finish()[0]
    assert {s.uid: s.gpu_seconds for s in row.shares} == {1000: 5, None: 5}
    assert next(s for s in row.shares if s.uid is None).reasons == ["identity_unavailable"]


@pytest.mark.parametrize(
    "complete,memory,reason", [(False, 512, "owners_incomplete"), (True, None, "memory_incomplete")]
)
def test_incomplete_owner_or_memory_records_never_guess_denominator(
    batch, complete, memory, reason
):
    worker = engine()
    owners = [process(1, 1000), process(2, 2000, memory)]
    for t in (0, 10):
        worker.update(sample(batch, t, owners, processes_complete=complete), t)
    row = worker.finish()[0]
    assert len(row.shares) == 1 and row.shares[0].uid is None
    assert row.shares[0].gpu_seconds == 10 and row.shares[0].unknown_memory_gpu_seconds == 10
    assert row.shares[0].reasons == [reason]


def test_identity_change_between_endpoints_is_unknown_until_stable(batch):
    worker = engine()
    for t, uid, birth in [(0, 1000, 42), (10, 2000, 99), (20, 2000, 99)]:
        worker.update(sample(batch, t, [process(uid=uid, start=birth)]), t)
    shares = {s.uid: s.gpu_seconds for s in worker.finish()[0].shares}
    assert shares == {None: 10, 2000: 10}


def test_active_memory_controller_and_small_allocations_produce_no_attribution(batch):
    for changes, owners in [
        ({"util_gpu": 6}, [process()]),
        ({"util_mem": 6}, [process()]),
        ({}, [process(memory=255)]),
    ]:
        worker = engine()
        for t in (0, 10):
            worker.update(sample(batch, t, owners, **changes), t)
        assert not worker.finish()


@pytest.mark.parametrize("changes", [{"mem_total_mb": float("inf")}, {"util_mem": True}])
def test_invalid_gpu_evidence_does_not_attribute_holder_time(batch, changes):
    worker = engine()
    for t in (0, 10):
        worker.update(sample(batch, t, [process()], **changes), t)
    assert not worker.finish()


def test_default_off_and_independent_of_diagnosis_grace_pause(batch):
    disabled = Attributor(Config())
    enabled = engine(diagnosis={"enabled": False})
    for t in (0, 10):
        b = sample(batch, t, [process()])
        assert disabled.update(b, t) == []
        enabled.update(b, t)
    assert disabled.previous is None and disabled.finish() == []
    assert enabled.finish()[0].shares[0].gpu_seconds == 10


def test_gaps_and_errors_do_not_become_idle_holder_time(batch):
    worker = engine()
    for tick in (0, 10, 100, 110, 120, 130):
        b = sample(batch, tick, [process()])
        if tick == 110:
            b = replace(b, errors=("unknown",))
        worker.update(b, tick)
    rows = worker.finish()
    # First minute was emitted at t=100; exclude the long gap and error-adjacent intervals.
    assert sum(s.gpu_seconds for row in rows for s in row.shares) == 10


def test_minute_boundary_splits_and_partial_flush(batch):
    worker = engine()
    assert worker.update(sample(batch, 55, [process()]), 0) == []
    rows = worker.update(sample(batch, 65, [process()]), 10)
    assert len(rows) == 1 and (rows[0].start, rows[0].end) == (55, 60)
    assert rows[0].shares[0].gpu_seconds == 5
    final = worker.finish()[0]
    assert (final.start, final.end) == (60, 65) and final.shares[0].gpu_seconds == 5


def test_owner_bound_and_duplicates(batch):
    worker = engine()
    owners = [process(n, n) for n in range(1, 130)]
    for t in (0, 10):
        worker.update(sample(batch, t, owners), t)
    share = worker.finish()[0].shares[0]
    assert share.uid is None and share.reasons == ["owner_limit"] and share.gpu_seconds == 10
    worker = engine()
    owners = [process(), process()]
    for t in (0, 10):
        worker.update(sample(batch, t, owners), t)
    assert worker.finish()[0].shares[0].gpu_seconds == 10


def test_clock_discontinuity_flushes_only_previously_observed_time(batch):
    worker = engine()
    for t in (0, 10):
        worker.update(sample(batch, t, [process()]), t)
    rows = worker.update(sample(batch, 10000, [process()]), 20)
    assert rows[0].shares[0].gpu_seconds == 10
    assert worker.finish() == []
