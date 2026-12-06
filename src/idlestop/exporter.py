"""Explicit read-only Prometheus export; no sampling or provider imports."""

from __future__ import annotations

import json
import math
import sqlite3
import time
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from idlestop.cost import amount

# Stable text 0.0.4 protocol, verified 2026-12-06:
# https://prometheus.io/docs/instrumenting/exposition_formats/
# https://prometheus.io/docs/practices/naming/
# Live WAL readers must not use immutable=1:
# https://sqlite.org/wal.html#read_only_databases
CONTENT_TYPE = "text/plain; version=0.0.4; charset=utf-8"
STATES = (
    "ACTIVE",
    "IDLE",
    "WARNING",
    "PRE_STOP_HOOK",
    "STOPPING",
    "STOPPED",
    "STOP_FAILED",
    "UNKNOWN",
)


class SnapshotUnavailable(RuntimeError):
    """Categorical failure; never include paths, payloads or SQLite exceptions."""


class _Gpu(BaseModel):
    model_config = ConfigDict(extra="ignore", allow_inf_nan=False)
    uuid: str = Field(pattern=r"^GPU-[A-Za-z0-9-]{1,128}$")
    util_gpu: int = Field(ge=0, le=100, strict=True)


class _Status(BaseModel):
    model_config = ConfigDict(extra="ignore", allow_inf_nan=False)
    ts: float = Field(ge=0)
    monitor_running: bool = Field(False, strict=True)
    known: bool = Field(False, strict=True)
    sample_interval: float = Field(10, gt=0)
    state: str = Field(max_length=64)
    gpus: list[_Gpu] = Field(default_factory=list, max_length=64)


def read_snapshot(home: Path) -> tuple[dict[str, object], dict[str, object]]:
    """One SQLite read transaction, no home creation, migration, or live probes."""
    path = home / "idlestop.db"
    connection = None
    try:
        connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=0.25)
        connection.row_factory = sqlite3.Row
        deadline = time.monotonic() + 0.5
        connection.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
        connection.execute("PRAGMA query_only=ON")
        connection.execute("BEGIN")
        version = connection.execute("SELECT MAX(version) FROM schema_version").fetchone()[0]
        if version not in (5, 6):
            raise SnapshotUnavailable("schema_not_supported")
        row = connection.execute(
            "SELECT substr(payload,1,65537),length(payload) FROM daemon_status WHERE id=1"
        ).fetchone()
        if row is None or row[1] > 65536:
            raise SnapshotUnavailable("status_unavailable")
        status: dict[str, object] = json.loads(row[0])
        counters = connection.execute("SELECT * FROM metric_counters WHERE id=1").fetchone()
        if counters is None or counters["epoch"] is None:
            raise SnapshotUnavailable("counter_epoch_unavailable")
        return status, dict(counters)
    except (sqlite3.Error, OSError, ValueError, TypeError):
        raise SnapshotUnavailable("snapshot_unavailable") from None
    finally:
        if connection is not None:
            connection.close()


def _label(value: str) -> str:
    return value.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def render_metrics(
    status: dict[str, object],
    counters: dict[str, object],
    now: float,
    stale_after: float | None = None,
) -> str:
    """Whitelist fields, omit unknown load/cost, and retain durable counter meanings."""
    try:
        sample = _Status.model_validate(status)
        if not math.isfinite(now) or now < 0:
            raise ValueError("invalid clock")
        idle = amount(counters["idle_seconds"])
        priced = amount(counters["priced_waste_dollars"])
        unpriced = amount(counters["unpriced_idle_seconds"])
        epoch = amount(counters["epoch"])
        stops = amount(counters["stops"])
        if unpriced > idle or stops != stops.to_integral_value():
            raise ValueError("inconsistent counters")
        expiry = max(60.0, 3 * sample.sample_interval) if stale_after is None else stale_after
        if not math.isfinite(expiry) or expiry <= 0:
            raise ValueError("invalid expiry")
        fresh = sample.monitor_running and 0 <= now - sample.ts <= expiry
        known = fresh and sample.known and bool(sample.gpus)
        known = known and len({g.uuid for g in sample.gpus}) == len(sample.gpus)
        known = known and sample.state in STATES[:-1]
        state = sample.state if known else "UNKNOWN"
        lines: list[str] = []

        def family(name: str, kind: str, help_text: str) -> None:
            lines.extend([f"# HELP {name} {help_text}", f"# TYPE {name} {kind}"])

        def value(name: str, number: object, labels: dict[str, str] | None = None) -> None:
            if not math.isfinite(float(str(number))):
                raise ValueError("nonfinite sample")
            suffix = (
                ""
                if not labels
                else "{" + ",".join(f'{k}="{_label(v)}"' for k, v in labels.items()) + "}"
            )
            lines.append(f"{name}{suffix} {number}")

        family(
            "idlestop_gpu_utilization",
            "gauge",
            "Latest complete GPU utilization in percent, not a fraction; UUID label.",
        )
        if known:
            for gpu in sample.gpus:
                value("idlestop_gpu_utilization", gpu.util_gpu, {"gpu": gpu.uuid})
        family(
            "idlestop_machine_state",
            "gauge",
            "One-hot policy state; UNKNOWN when stopped, stale or telemetry is incomplete.",
        )
        for label in STATES:
            value("idlestop_machine_state", int(label == state), {"state": label})
        family(
            "idlestop_idle_seconds_total",
            "counter",
            "Qualified observed IDLE/WARNING seconds since counter epoch; "
            "excludes gaps and downtime.",
        )
        value("idlestop_idle_seconds_total", idle)
        family(
            "idlestop_estimated_waste_dollars_total",
            "counter",
            "Estimated full qualified-idle USD since epoch; "
            "omitted if any counted time is unpriced.",
        )
        if unpriced == 0:
            value("idlestop_estimated_waste_dollars_total", priced)
        family(
            "idlestop_priced_waste_dollars_total",
            "counter",
            "Estimated priced subtotal of qualified-idle USD since epoch, "
            "not necessarily the full total.",
        )
        value("idlestop_priced_waste_dollars_total", priced)
        family(
            "idlestop_unpriced_idle_seconds_total",
            "counter",
            "Qualified idle seconds lacking a historical price since epoch.",
        )
        value("idlestop_unpriced_idle_seconds_total", unpriced)
        family(
            "idlestop_stops_total",
            "counter",
            "Accepted stop or terminate requests since epoch, not confirmed shutdowns.",
        )
        value("idlestop_stops_total", stops)
        family(
            "idlestop_counter_epoch_seconds",
            "gauge",
            "Unix timestamp of the first Phase 5 observation or eligible accepted request.",
        )
        value("idlestop_counter_epoch_seconds", epoch)
        family(
            "idlestop_snapshot_fresh",
            "gauge",
            "One when a running monitor's persisted heartbeat is fresh; "
            "no process or provider probe.",
        )
        value("idlestop_snapshot_fresh", int(fresh))
        family(
            "idlestop_telemetry_known",
            "gauge",
            "One when the fresh persisted observation contains complete supported GPU telemetry.",
        )
        value("idlestop_telemetry_known", int(known))
        family(
            "idlestop_heartbeat_age_seconds",
            "gauge",
            "Age of persisted heartbeat; omitted if its timestamp is in the future.",
        )
        if now >= sample.ts:
            value("idlestop_heartbeat_age_seconds", now - sample.ts)
        return "\n".join(lines) + "\n"
    except (ValueError, TypeError, KeyError, OverflowError):
        raise SnapshotUnavailable("invalid_snapshot") from None
