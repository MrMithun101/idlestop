"""Opt-in idle-holder GPU time shares, independent of policy and dollar accounting."""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from typing import Literal, Optional

from pydantic import Field

from idlestop.config import Config, StrictModel
from idlestop.cost import overlap
from idlestop.diagnose import Diagnoser
from idlestop.gpu.base import GpuProcess, GpuSample, SampleBatch

Reason = Literal["identity_unavailable", "owners_incomplete", "memory_incomplete", "owner_limit"]
Scope = Literal["host_effective_uid", "synthetic"]


class UserShare(StrictModel):
    uid: Optional[int] = Field(None, ge=0, le=4294967294, strict=True)
    gpu_seconds: float = Field(0, ge=0)
    known_memory_mib_seconds: float = Field(0, ge=0)
    unknown_memory_gpu_seconds: float = Field(0, ge=0)
    max_process_memory_mb: Optional[int] = Field(None, ge=0)
    reasons: list[Reason] = Field(default_factory=list, max_length=4)


class AttributionMinute(StrictModel):
    schema_version: Literal[1] = 1
    start: float = Field(ge=0)
    end: float = Field(ge=0)
    gpu_uuid: str
    gpu_index: int = Field(ge=0)
    scope: Scope
    threshold_mb: int = Field(gt=0)
    shares: list[UserShare] = Field(default_factory=list, max_length=129)


class Attributor:
    """At most one pending minute, 64 GPUs and 128 known UIDs per GPU."""

    def __init__(self, config: Config, scope: Scope = "host_effective_uid") -> None:
        self.config = config
        self.scope = scope
        self.previous: tuple[float, SampleBatch] | None = None
        self.pending: dict[tuple[int, str], AttributionMinute] = {}
        self.users: dict[tuple[int, str], dict[int | None, UserShare]] = {}

    def finish(self) -> list[AttributionMinute]:
        records = list(self.pending.values())
        self.pending.clear()
        self.users.clear()
        return records

    def update(self, batch: SampleBatch, tick: float) -> list[AttributionMinute]:
        if not self.config.attribution.enabled:
            return []
        if not math.isfinite(tick) or not math.isfinite(batch.ts) or batch.ts < 0:
            self.previous = None
            return self.finish()
        previous = self.previous
        self.previous = (tick, batch)
        if previous is None:
            return []
        old_tick, old = previous
        dt = tick - old_tick
        wall_dt = batch.ts - old.ts
        inventory = {g.uuid: g.index for g in batch.gpus}
        old_inventory = {g.uuid: g.index for g in old.gpus}
        if dt <= 0 or wall_dt <= 0 or abs(wall_dt - dt) > 5 or inventory != old_inventory:
            return self.finish()
        if (
            dt <= self.config.detection.sample_interval * 1.5
            and Diagnoser._valid(batch)
            and Diagnoser._valid(old)
        ):
            cursor = old.ts
            while cursor < batch.ts:
                bucket = int(cursor // 60) * 60
                end = min(batch.ts, bucket + 60)
                seconds = dt * (end - cursor) / wall_dt
                old_gpus = {g.uuid: g for g in old.gpus}
                for gpu in batch.gpus:
                    if (
                        gpu.util_gpu <= self.config.detection.gpu_util_threshold
                        and gpu.util_mem <= self.config.detection.mem_util_threshold
                    ):
                        prior = old_gpus[gpu.uuid]
                        previous_owners = {(p.pid, p.start_time_ticks): p for p in prior.processes}
                        previous_memory_complete = all(
                            p.mem_used_mb is not None and 0 <= p.mem_used_mb <= prior.mem_total_mb
                            for p in prior.processes
                        )
                        # Current membership supplies the share denominator, but
                        # a UID needs the same identity at both observed endpoints.
                        processes = [
                            replace(p, uid=None)
                            if (
                                (p.pid, p.start_time_ticks) not in previous_owners
                                or previous_owners[(p.pid, p.start_time_ticks)].uid != p.uid
                            )
                            else p
                            for p in gpu.processes
                        ]
                        observed = replace(
                            gpu,
                            processes=processes,
                            processes_complete=gpu.processes_complete and prior.processes_complete,
                        )
                        self._add(observed, bucket, cursor, end, seconds, previous_memory_complete)
                cursor = end
        complete = [key for key in self.pending if key[0] < int(batch.ts // 60) * 60]
        records = [self.pending.pop(key) for key in complete]
        for key in complete:
            self.users.pop(key)
        return records

    def _parts(self, gpu: GpuSample) -> list[tuple[GpuProcess | None, Reason | None]]:
        threshold = self.config.diagnosis.holding_memory_mb
        owners: dict[int, GpuProcess] = {}
        complete = gpu.processes_complete
        for p in gpu.processes:
            if p.pid <= 0 or (p.pid in owners and owners[p.pid] != p):
                complete = False
            owners[p.pid] = p
        if len(owners) > 128:
            return [(None, "owner_limit")] if gpu.mem_used_mb >= threshold else []
        if not complete or not owners:
            return [(None, "owners_incomplete")] if gpu.mem_used_mb >= threshold else []
        if any(
            p.mem_used_mb is None or not 0 <= p.mem_used_mb <= gpu.mem_total_mb
            for p in owners.values()
        ):
            return [(None, "memory_incomplete")] if gpu.mem_used_mb >= threshold else []
        return [
            (p, None)
            for p in owners.values()
            if p.mem_used_mb is not None and p.mem_used_mb >= threshold
        ]

    def _add(
        self,
        gpu: GpuSample,
        bucket: int,
        start: float,
        end: float,
        seconds: float,
        previous_memory_complete: bool = True,
    ) -> None:
        parts = self._parts(gpu)
        if not previous_memory_complete and gpu.processes_complete:
            parts = (
                [(None, "memory_incomplete")]
                if gpu.mem_used_mb >= self.config.diagnosis.holding_memory_mb
                else []
            )
        if not parts:
            return
        key = (bucket, gpu.uuid)
        if key not in self.pending:
            self.pending[key] = AttributionMinute(
                start=start,
                end=end,
                gpu_uuid=gpu.uuid,
                gpu_index=gpu.index,
                scope=self.scope,
                threshold_mb=self.config.diagnosis.holding_memory_mb,
            )
            self.users[key] = {}
        record = self.pending[key]
        record.end = max(record.end, end)
        users = self.users[key]
        for process, reason in parts:
            uid = None
            if (
                process is not None
                and process.uid is not None
                and process.start_time_ticks is not None
                and 0 <= process.uid < 4294967295
            ):
                uid = process.uid
            if uid is None and reason is None:
                reason = "identity_unavailable"
            if uid is not None and uid not in users and len(users) - int(None in users) >= 128:
                uid, reason = None, "owner_limit"
            if uid not in users:
                users[uid] = UserShare(uid=uid)
                record.shares.append(users[uid])
            share = users[uid]
            share.gpu_seconds += seconds / len(parts)
            if process is not None and process.mem_used_mb is not None:
                share.known_memory_mib_seconds += process.mem_used_mb * seconds
                share.max_process_memory_mb = max(
                    share.max_process_memory_mb or 0, process.mem_used_mb
                )
            else:
                share.unknown_memory_gpu_seconds += seconds / len(parts)
            if reason is not None and reason not in share.reasons:
                share.reasons.append(reason)


@dataclass
class _User:
    uid: int | None
    scope: str
    start: float
    end: float
    seconds: float = 0
    memory: float = 0
    memory_unknown: float = 0
    maximum: int | None = None
    clipped: bool = False
    gpus: dict[tuple[str, int], float] = field(default_factory=dict)
    reasons: set[str] = field(default_factory=set)
    thresholds: set[int] = field(default_factory=set)

    def report(self) -> dict[str, object]:
        return {
            "uid": self.uid,
            "scope": self.scope,
            "gpu_seconds": self.seconds,
            "gpu_hours": self.seconds / 3600,
            "memory_mib_seconds": None if self.memory_unknown else self.memory,
            "known_memory_mib_seconds": self.memory,
            "unknown_memory_gpu_seconds": self.memory_unknown,
            "max_reported_process_memory_mb": self.maximum,
            "first_record_start": self.start,
            "last_record_end": self.end,
            "range_clipping_approximate": self.clipped,
            "gpus": [
                {"uuid": uuid, "index": index, "gpu_seconds": seconds}
                for (uuid, index), seconds in sorted(self.gpus.items())
            ],
            "unknown_reasons": sorted(self.reasons),
            "holding_memory_thresholds_mb": sorted(self.thresholds),
        }


def summarize_attribution(
    records: Iterable[AttributionMinute],
    since: float,
    until: float,
) -> dict[str, object]:
    users: dict[tuple[str, int], _User] = {}
    count = 0
    for record in records:
        duration = record.end - record.start
        selected = overlap(record.start, record.end, since, until)
        if duration <= 0 or selected <= 0:
            continue
        count += 1
        fraction = selected / duration
        for share in record.shares:
            key = (record.scope, -1 if share.uid is None else share.uid)
            if key not in users:
                users[key] = _User(share.uid, record.scope, record.start, record.end)
            user = users[key]
            seconds = share.gpu_seconds * fraction
            user.start = min(user.start, record.start)
            user.end = max(user.end, record.end)
            user.seconds += seconds
            user.memory += share.known_memory_mib_seconds * fraction
            user.memory_unknown += share.unknown_memory_gpu_seconds * fraction
            if share.max_process_memory_mb is not None:
                user.maximum = max(user.maximum or 0, share.max_process_memory_mb)
            user.clipped |= selected < duration
            gpu = (record.gpu_uuid, record.gpu_index)
            user.gpus[gpu] = user.gpus.get(gpu, 0) + seconds
            user.reasons.update(share.reasons)
            user.thresholds.add(record.threshold_mb)
    return {
        "attribution_schema_version": 1,
        "attribution_record_count": count,
        "attribution_gpu_seconds": sum(u.seconds for u in users.values()),
        "user_attribution": [u.report() for _, u in sorted(users.items())],
        "attribution_notes": [
            "Opt-in effective-UID idle-holder evidence, not user charges or enforcement signals.",
            "GPU-seconds are split equally among qualifying processes, then grouped by UID; "
            "multiple idle GPUs can contribute more than one wall-second at a time.",
            "Unknown owners stay in an explicit bucket; incomplete enumeration/memory "
            "does not supply a guessed share denominator.",
            "Boundary-minute statistics are proportionally approximate; "
            "maxima refer to full records.",
            "UIDs describe observed host credentials in this home, not permanent people. "
            "Synthetic scopes are separate; no usernames, argv or Prometheus UID labels "
            "are stored.",
            "Disabling attribution stops new collection; "
            "retained numeric UID records remain reportable.",
        ],
    }
