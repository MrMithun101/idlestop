"""Versioned SQLite state, minute summaries, durable controls, and JSONL outbox."""

from __future__ import annotations

import json
import os
import sqlite3
import time
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

from idlestop.attribution import AttributionMinute
from idlestop.cost import PriceQuote, amount, dollars
from idlestop.detector import Detection
from idlestop.diagnose import DiagnosisWindow
from idlestop.gpu.base import SampleBatch
from idlestop.policy import Transition

SCHEMA = """
CREATE TABLE samples (
    ts REAL PRIMARY KEY, gpu_count INTEGER NOT NULL, avg_util REAL NOT NULL,
    max_util REAL NOT NULL, mem_used_mb REAL NOT NULL, net_mbps REAL,
    state TEXT NOT NULL, sample_count INTEGER NOT NULL
);
CREATE TABLE gpu_sample_minutes (
    ts REAL NOT NULL, uuid TEXT NOT NULL, gpu_index INTEGER NOT NULL,
    avg_util REAL NOT NULL, max_util REAL NOT NULL, mem_used_mb REAL NOT NULL,
    idle_fraction REAL NOT NULL, sample_count INTEGER NOT NULL,
    PRIMARY KEY (ts, uuid)
);
CREATE TABLE idle_periods (
    id INTEGER PRIMARY KEY, start REAL NOT NULL, end REAL,
    duration REAL, estimated_dollars REAL, outcome TEXT NOT NULL
);
CREATE TABLE events (
    id INTEGER PRIMARY KEY, ts REAL NOT NULL, payload TEXT NOT NULL,
    mirrored INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE daemon_status (id INTEGER PRIMARY KEY CHECK (id = 1), payload TEXT NOT NULL);
CREATE TABLE control_requests (
    id INTEGER PRIMARY KEY, created REAL NOT NULL, command TEXT NOT NULL,
    duration REAL NOT NULL, acknowledged REAL
);
CREATE TABLE control_state (
    id INTEGER PRIMARY KEY CHECK (id = 1), pause_until REAL NOT NULL DEFAULT 0,
    last_wall REAL, last_mono REAL
);
INSERT INTO control_state(id) VALUES (1);
CREATE INDEX events_ts ON events(ts);
"""


SCHEMA_2 = """
ALTER TABLE idle_periods ADD COLUMN price_per_hour TEXT;
ALTER TABLE idle_periods ADD COLUMN price_metadata TEXT;
ALTER TABLE idle_periods ADD COLUMN provider TEXT NOT NULL DEFAULT 'none';
ALTER TABLE idle_periods ADD COLUMN cancel_window REAL NOT NULL DEFAULT 600;
ALTER TABLE idle_periods ADD COLUMN savings_cap_hours REAL NOT NULL DEFAULT 12;
ALTER TABLE idle_periods ADD COLUMN observed_until REAL;
UPDATE idle_periods SET observed_until=end WHERE end IS NOT NULL;
CREATE TABLE notification_attempts (
    id INTEGER PRIMARY KEY, idle_period_id INTEGER NOT NULL, channel TEXT NOT NULL,
    attempted_at REAL NOT NULL, status TEXT NOT NULL DEFAULT 'pending', detail TEXT,
    UNIQUE(idle_period_id,channel)
);
CREATE TABLE notification_limits (channel TEXT PRIMARY KEY, last_attempt REAL NOT NULL);
CREATE INDEX idle_periods_start ON idle_periods(start);
"""

SCHEMA_3 = """
ALTER TABLE idle_periods ADD COLUMN enforced INTEGER NOT NULL DEFAULT 0;
ALTER TABLE notification_attempts RENAME TO notification_attempts_v2;
CREATE TABLE notification_attempts (
    id INTEGER PRIMARY KEY, idle_period_id INTEGER NOT NULL, channel TEXT NOT NULL,
    attempted_at REAL NOT NULL, status TEXT NOT NULL DEFAULT 'pending', detail TEXT,
    kind TEXT NOT NULL DEFAULT 'dry_run', UNIQUE(idle_period_id,channel,kind)
);
INSERT INTO notification_attempts(id,idle_period_id,channel,attempted_at,status,detail)
SELECT id,idle_period_id,channel,attempted_at,status,detail FROM notification_attempts_v2;
DROP TABLE notification_attempts_v2;
UPDATE notification_limits SET channel=channel || ':dry_run';
CREATE TABLE stop_actions (
    id INTEGER PRIMARY KEY, idle_period_id INTEGER NOT NULL,
    provider TEXT NOT NULL, target TEXT NOT NULL, mode TEXT NOT NULL,
    requested_at REAL NOT NULL, accepted_at REAL, observed_restart REAL,
    status TEXT NOT NULL, detail TEXT,
    price_per_hour TEXT, price_metadata TEXT, savings_cap_hours REAL NOT NULL
);
CREATE INDEX stop_actions_accepted ON stop_actions(accepted_at);
"""

SCHEMA_4 = """
CREATE TABLE diagnosis_windows (
    session TEXT NOT NULL, start REAL NOT NULL, end REAL NOT NULL,
    evidence TEXT NOT NULL, price_metadata TEXT NOT NULL,
    PRIMARY KEY (session,start), CHECK (end > start)
);
CREATE INDEX diagnosis_windows_end ON diagnosis_windows(end);
"""

SCHEMA_5 = """
CREATE TABLE metric_counters (
    id INTEGER PRIMARY KEY CHECK (id=1), epoch REAL,
    idle_seconds TEXT NOT NULL DEFAULT '0',
    priced_waste_dollars TEXT NOT NULL DEFAULT '0',
    unpriced_idle_seconds TEXT NOT NULL DEFAULT '0',
    stops INTEGER NOT NULL DEFAULT 0
);
INSERT INTO metric_counters(id) VALUES (1);
ALTER TABLE idle_periods ADD COLUMN metric_accounted_until REAL;
ALTER TABLE stop_actions ADD COLUMN metrics_eligible INTEGER NOT NULL DEFAULT 0;
ALTER TABLE stop_actions ADD COLUMN metric_counted INTEGER NOT NULL DEFAULT 0;
"""

SCHEMA_6 = """
CREATE TABLE attribution_minutes (
    session TEXT NOT NULL, start REAL NOT NULL, end REAL NOT NULL,
    gpu_uuid TEXT NOT NULL, evidence TEXT NOT NULL,
    PRIMARY KEY(session,start,gpu_uuid), CHECK(end>start)
);
CREATE INDEX attribution_minutes_end ON attribution_minutes(end);
"""


@dataclass(frozen=True)
class Controls:
    pause_until: float
    cancelled: bool
    acknowledged: tuple[int, ...]
    clock_jump: bool = False


class Storage:
    def __init__(self, home: Path) -> None:
        home.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.home = home
        self.connection = sqlite3.connect(home / "idlestop.db", timeout=3)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA busy_timeout=3000")
        deadline = time.monotonic() + 3
        while True:
            try:
                self.connection.execute("PRAGMA journal_mode=WAL").fetchone()
                break
            except sqlite3.OperationalError as error:
                # Switching a fresh database into WAL may return BUSY immediately,
                # even with busy_timeout. Bound this startup-only retry.
                # https://sqlite.org/wal.html#sometimes_queries_return_sqlite_busy_in_wal_mode
                if "locked" not in str(error).lower() or time.monotonic() >= deadline:
                    self.connection.close()
                    raise
                time.sleep(0.01)
        # Readers used during startup can race the daemon's first connection.
        # Serialize before inspecting the schema version, not just before DDL.
        try:
            self.connection.execute("BEGIN IMMEDIATE")
            self.connection.execute(
                "CREATE TABLE IF NOT EXISTS schema_version(version INTEGER PRIMARY KEY)"
            )
            row = self.connection.execute("SELECT MAX(version) FROM schema_version").fetchone()
            version = int(row[0] or 0)
            if version > 6:
                raise ValueError("Database schema is newer than this idlestop version")
            if version == 0:
                # https://docs.python.org/3/library/sqlite3.html#sqlite3.Connection.executescript
                # executescript implicitly commits an existing transaction; execute
                # these fixed migration statements individually to retain the lock.
                for statement in SCHEMA.split(";"):
                    if statement.strip():
                        self.connection.execute(statement)
                self.connection.execute("INSERT INTO schema_version VALUES (1)")
            if version < 2:
                for statement in SCHEMA_2.split(";"):
                    if statement.strip():
                        self.connection.execute(statement)
                self.connection.execute("INSERT INTO schema_version VALUES (2)")
            if version < 3:
                for statement in SCHEMA_3.split(";"):
                    if statement.strip():
                        self.connection.execute(statement)
                self.connection.execute("INSERT INTO schema_version VALUES (3)")
            if version < 4:
                for statement in SCHEMA_4.split(";"):
                    if statement.strip():
                        self.connection.execute(statement)
                self.connection.execute("INSERT INTO schema_version VALUES (4)")
            if version < 5:
                for statement in SCHEMA_5.split(";"):
                    if statement.strip():
                        self.connection.execute(statement)
                self.connection.execute("INSERT INTO schema_version VALUES (5)")
            if version < 6:
                for statement in SCHEMA_6.split(";"):
                    if statement.strip():
                        self.connection.execute(statement)
                self.connection.execute("INSERT INTO schema_version VALUES (6)")
            self.connection.commit()
        except BaseException:
            self.connection.rollback()
            self.connection.close()
            raise
        self.last_observation: tuple[float, float, bool] | None = None
        self.minute: int | None = None
        self.pending: list[tuple[SampleBatch, Detection, str]] = []
        (home / "idlestop.db").chmod(0o600)

    def close(self) -> None:
        try:
            self.flush_samples()
            self.mirror_events()
        finally:
            self.connection.close()

    def record_transition(
        self,
        transition: Transition,
        price: PriceQuote | None = None,
        cancel_window: float = 600,
        savings_cap_hours: float = 12,
        end_at: float | None = None,
    ) -> int:
        with self.connection:
            cursor = self.connection.execute(
                "INSERT INTO events(ts,payload) VALUES (?,?)",
                (transition.ts, json.dumps(asdict(transition), allow_nan=False)),
            )
            event_id = int(cursor.lastrowid or 0)
            period_states = {"IDLE", "WARNING"}
            if transition.to_state in period_states and transition.from_state not in period_states:
                self.connection.execute(
                    "INSERT INTO idle_periods(start,outcome,price_per_hour,price_metadata,provider,"
                    "cancel_window,savings_cap_hours,observed_until) "
                    "VALUES (?, 'dry-run',?,?,?,?,?,?)",
                    (
                        transition.ts,
                        None if price is None or price.hourly is None else str(price.hourly),
                        None if price is None else price.to_json(),
                        "none" if price is None else price.provider,
                        cancel_window,
                        savings_cap_hours,
                        transition.ts,
                    ),
                )
            elif (
                transition.from_state in period_states and transition.to_state not in period_states
            ):
                self._close_idle(transition.ts if end_at is None else end_at, "resumed")
            if transition.to_state == "WARNING":
                self.connection.execute(
                    "UPDATE idle_periods SET outcome='enforce',enforced=1 WHERE end IS NULL"
                )
        self.mirror_events()
        return event_id

    def record_message(self, ts: float, state: str, reason: str) -> None:
        self.record_transition(Transition(ts, state, state, reason, 0, 0, None))

    def mirror_events(self) -> None:
        with self.connection:
            # Serialize outbox readers as well as acknowledgements. Otherwise two
            # CLI/daemon connections can append the same batch concurrently.
            # https://www.sqlite.org/lang_transaction.html#immediate
            self.connection.execute("BEGIN IMMEDIATE")
            rows = self.connection.execute(
                "SELECT id,payload FROM events WHERE mirrored=0 ORDER BY id"
            ).fetchall()
            if not rows:
                return
            path = self.home / "events.jsonl"
            with path.open("a+b") as stream:
                path.chmod(0o600)
                stream.seek(0, os.SEEK_END)
                if stream.tell():
                    stream.seek(-1, os.SEEK_END)
                    if stream.read(1) != b"\n":
                        # Preserve a crash-torn tail, but do not join a replayed
                        # event to it and then falsely acknowledge that event.
                        stream.write(b"\n")
                for row in rows:
                    payload = json.loads(row["payload"])
                    payload["event_id"] = row["id"]
                    stream.write((json.dumps(payload, allow_nan=False) + "\n").encode("utf-8"))
                stream.flush()
                os.fsync(stream.fileno())
            self.connection.executemany(
                "UPDATE events SET mirrored=1 WHERE id=?", [(row["id"],) for row in rows]
            )

    def _close_idle(self, ts: float, outcome: str | None = None) -> None:
        for row in self.connection.execute(
            "SELECT * FROM idle_periods WHERE end IS NULL"
        ).fetchall():
            end = max(float(row["start"]), ts)
            rate = None if row["price_per_hour"] is None else amount(row["price_per_hour"])
            estimated = dollars(end - float(row["start"]), rate)
            self.connection.execute(
                "UPDATE idle_periods SET end=?,duration=?,estimated_dollars=?,outcome=? WHERE id=?",
                (
                    end,
                    end - float(row["start"]),
                    None if estimated is None else str(estimated),
                    outcome or row["outcome"],
                    row["id"],
                ),
            )

    def observed_idle_until(self) -> float | None:
        row = self.connection.execute(
            "SELECT COALESCE(observed_until,start) FROM idle_periods "
            "WHERE end IS NULL ORDER BY id DESC LIMIT 1"
        ).fetchone()
        return None if row is None else float(row[0])

    def advance_idle(self, wall: float, monotonic: float, known: bool, interval: float) -> None:
        previous = self.last_observation
        self.last_observation = (wall, monotonic, known)
        with self.connection:
            self._metric_epoch(wall)
        if previous is None or not known or not previous[2]:
            return
        dt = monotonic - previous[1]
        if not 0 < dt <= interval * 1.5 or abs((wall - previous[0]) - dt) > 5:
            return
        with self.connection:
            for row in self.connection.execute(
                "SELECT * FROM idle_periods WHERE end IS NULL"
            ).fetchall():
                totals = self.connection.execute(
                    "SELECT * FROM metric_counters WHERE id=1"
                ).fetchone()
                cursor = row["metric_accounted_until"]
                base = max(
                    float(row["start"]),
                    previous[0],
                    float(totals["epoch"]),
                    float(cursor) if cursor is not None else previous[0],
                )
                seconds = max(0.0, wall - base)
                rate = None if row["price_per_hour"] is None else amount(row["price_per_hour"])
                value = dollars(seconds, rate)
                self.connection.execute(
                    "UPDATE metric_counters SET idle_seconds=?,priced_waste_dollars=?,"
                    "unpriced_idle_seconds=? WHERE id=1",
                    (
                        str(amount(totals["idle_seconds"]) + amount(seconds)),
                        str(amount(totals["priced_waste_dollars"]) + (value or amount(0))),
                        str(
                            amount(totals["unpriced_idle_seconds"])
                            + (amount(seconds) if value is None else amount(0))
                        ),
                    ),
                )
                self.connection.execute(
                    "UPDATE idle_periods SET metric_accounted_until=? WHERE id=?",
                    (max(base, wall), row["id"]),
                )
            self.connection.execute(
                "UPDATE idle_periods SET observed_until=? WHERE end IS NULL", (wall,)
            )

    def _metric_epoch(self, wall: float) -> None:
        self.connection.execute(
            "UPDATE metric_counters SET epoch=? WHERE id=1 AND epoch IS NULL", (wall,)
        )

    def metric_totals(self) -> dict[str, object]:
        return dict(self.connection.execute("SELECT * FROM metric_counters WHERE id=1").fetchone())

    def finish_idle(self, ts: float) -> None:
        # Never extend a crash-abandoned period to restart time. Legacy v1 open
        # rows can use the last recorded status heartbeat, but have no known price.
        status = self.read_status()
        legacy = float(str(status.get("ts", 0))) if status else 0.0
        with self.connection:
            for row in self.connection.execute(
                "SELECT * FROM idle_periods WHERE end IS NULL"
            ).fetchall():
                observed = row["observed_until"]
                if observed is None:
                    observed = max(float(row["start"]), min(ts, legacy))
                self._close_idle(min(ts, float(observed)))

    def current_idle(self) -> dict[str, object] | None:
        row = self.connection.execute(
            "SELECT * FROM idle_periods WHERE end IS NULL ORDER BY id DESC LIMIT 1"
        ).fetchone()
        return None if row is None else dict(row)

    def periods(self, since: float, until: float) -> list[dict[str, object]]:
        rows = self.connection.execute(
            "SELECT * FROM idle_periods WHERE start<? AND COALESCE(end,observed_until,start)>? "
            "ORDER BY start",
            (until, since),
        ).fetchall()
        return [dict(row) for row in rows]

    def claim_notification(
        self, period_id: int, channel: str, ts: float, cooldown: float, kind: str = "dry_run"
    ) -> int | None:
        if channel not in ("slack", "discord", "ntfy"):
            raise ValueError("unknown notification channel")
        if kind not in {"dry_run", "warning", "cancelled", "stopping", "accepted", "error"}:
            raise ValueError("unknown notification kind")
        limit_key = f"{channel}:{kind}"
        self.connection.execute("BEGIN IMMEDIATE")
        try:
            active = self.connection.execute(
                "SELECT id FROM idle_periods WHERE id=? AND (end IS NULL OR ? != 'dry_run')",
                (period_id, kind),
            ).fetchone()
            limit = self.connection.execute(
                "SELECT last_attempt FROM notification_limits WHERE channel=?",
                (limit_key,),
            ).fetchone()
            if active is None or (limit is not None and ts - float(limit[0]) < cooldown):
                self.connection.commit()
                return None
            cursor = self.connection.execute(
                "INSERT OR IGNORE INTO notification_attempts"
                "(idle_period_id,channel,attempted_at,kind) VALUES (?,?,?,?)",
                (period_id, channel, ts, kind),
            )
            if cursor.rowcount == 0:
                self.connection.commit()
                return None
            attempt = int(cursor.lastrowid or 0)
            self.connection.execute(
                "INSERT OR REPLACE INTO notification_limits VALUES (?,?)", (limit_key, ts)
            )
            self.connection.commit()
            return attempt
        except BaseException:
            self.connection.rollback()
            raise

    def finish_notification(self, attempt_id: int, success: bool, detail: str) -> None:
        with self.connection:
            self.connection.execute(
                "UPDATE notification_attempts SET status=?,detail=? WHERE id=?",
                ("sent" if success else "failed", detail, attempt_id),
            )

    def notifications_finished(self, attempts: tuple[int, ...]) -> bool:
        return all(
            (
                row := self.connection.execute(
                    "SELECT status FROM notification_attempts WHERE id=?", (attempt,)
                ).fetchone()
            )
            is not None
            and row[0] != "pending"
            for attempt in attempts
        )

    def interrupt_notifications(self) -> None:
        with self.connection:
            self.connection.execute(
                "UPDATE notification_attempts SET status='interrupted',detail='delivery_unknown' "
                "WHERE status='pending'"
            )

    def begin_stop_action(
        self, period_id: int, provider: str, target: str, mode: str, ts: float
    ) -> int:
        row = self.connection.execute(
            "SELECT * FROM idle_periods WHERE id=?", (period_id,)
        ).fetchone()
        if row is None:
            raise ValueError("Stop action requires a recorded idle period")
        with self.connection:
            cursor = self.connection.execute(
                "INSERT INTO stop_actions(idle_period_id,provider,target,mode,requested_at,status,"
                "price_per_hour,price_metadata,savings_cap_hours,metrics_eligible) "
                "VALUES (?,?,?,?,?,'dispatching',?,?,?,1)",
                (
                    period_id,
                    provider,
                    target,
                    mode,
                    ts,
                    row["price_per_hour"],
                    row["price_metadata"],
                    row["savings_cap_hours"],
                ),
            )
            return int(cursor.lastrowid or 0)

    def finish_stop_action(self, action_id: int, ts: float, success: bool, detail: str) -> None:
        with self.connection:
            self.connection.execute(
                "UPDATE stop_actions SET status=?,accepted_at=?,detail=? WHERE id=?",
                (
                    "accepted" if success else "failed_or_unknown",
                    ts if success else None,
                    detail,
                    action_id,
                ),
            )
            if success:
                changed = self.connection.execute(
                    "UPDATE stop_actions SET metric_counted=1 WHERE id=? "
                    "AND metrics_eligible=1 AND metric_counted=0",
                    (action_id,),
                ).rowcount
                if changed:
                    self._metric_epoch(ts)
                    self.connection.execute("UPDATE metric_counters SET stops=stops+1 WHERE id=1")
                self.connection.execute(
                    "UPDATE idle_periods SET outcome='stop-request-accepted' WHERE id="
                    "(SELECT idle_period_id FROM stop_actions WHERE id=?)",
                    (action_id,),
                )

    def recover_stop_actions(self, ts: float, provider: str, target: str) -> None:
        with self.connection:
            self.connection.execute(
                "UPDATE stop_actions SET status='delivery_unknown',detail='daemon_restarted' "
                "WHERE status='dispatching'"
            )
            self.connection.execute(
                "UPDATE stop_actions SET observed_restart=? WHERE accepted_at IS NOT NULL "
                "AND observed_restart IS NULL AND provider=? AND target=? AND mode='stop'",
                (ts, provider, target),
            )

    def stop_estimates(self, since: float, until: float) -> list[dict[str, object]]:
        rows = self.connection.execute(
            "SELECT * FROM stop_actions WHERE accepted_at>=? AND accepted_at<? "
            "ORDER BY accepted_at",
            (since, until),
        ).fetchall()
        return [dict(row) for row in rows]

    def write_status(self, payload: dict[str, object]) -> None:
        with self.connection:
            self.connection.execute(
                "INSERT OR REPLACE INTO daemon_status VALUES (1,?)",
                (json.dumps(payload, allow_nan=False),),
            )

    def record_diagnosis(self, session: str, window: DiagnosisWindow, price: PriceQuote) -> None:
        # Validate the fixed privacy schema again at the persistence boundary;
        # mutable live GPU/process samples can never be serialized here.
        clean = DiagnosisWindow.model_validate(window.model_dump())
        with self.connection:
            self.connection.execute(
                "INSERT OR IGNORE INTO diagnosis_windows VALUES (?,?,?,?,?)",
                (session, clean.start, clean.end, clean.model_dump_json(), price.to_json()),
            )

    def diagnoses(
        self, since: float, until: float
    ) -> Iterator[tuple[str, DiagnosisWindow, dict[str, object]]]:
        cursor = self.connection.execute(
            "SELECT * FROM diagnosis_windows WHERE end>? AND start<? ORDER BY start,session",
            (since, until),
        )
        for row in cursor:
            quote: dict[str, object] = json.loads(row["price_metadata"])
            yield row["session"], DiagnosisWindow.model_validate_json(row["evidence"]), quote

    def record_attribution(self, session: str, records: list[AttributionMinute]) -> None:
        with self.connection:
            for record in records:
                clean = AttributionMinute.model_validate(record.model_dump())
                self.connection.execute(
                    "INSERT OR IGNORE INTO attribution_minutes VALUES(?,?,?,?,?)",
                    (session, clean.start, clean.end, clean.gpu_uuid, clean.model_dump_json()),
                )

    def attributions(self, since: float, until: float) -> Iterator[AttributionMinute]:
        for row in self.connection.execute(
            "SELECT evidence FROM attribution_minutes WHERE end>? AND start<? ORDER BY start",
            (since, until),
        ):
            yield AttributionMinute.model_validate_json(row[0])

    def read_status(self) -> dict[str, object] | None:
        row = self.connection.execute("SELECT payload FROM daemon_status WHERE id=1").fetchone()
        if row is None:
            return None
        result: dict[str, object] = json.loads(row[0])
        return result

    def mark_monitor_stopped(self) -> None:
        status = self.read_status()
        if status is not None:
            status["monitor_running"] = False
            self.write_status(status)

    def request(
        self, command: Literal["pause", "resume", "cancel"], ts: float, duration: float = 0
    ) -> int:
        if command not in ("pause", "resume", "cancel") or duration < 0:
            raise ValueError("invalid daemon control request")
        with self.connection:
            cursor = self.connection.execute(
                "INSERT INTO control_requests(created,command,duration) VALUES (?,?,?)",
                (ts, command, duration),
            )
        return int(cursor.lastrowid or 0)

    def controls(self, wall: float, monotonic: float) -> Controls:
        # BEGIN IMMEDIATE serializes multiple CLI writers with the daemon reader.
        self.connection.execute("BEGIN IMMEDIATE")
        try:
            row = self.connection.execute("SELECT * FROM control_state WHERE id=1").fetchone()
            pause_until = float(row["pause_until"])
            jump = False
            if row["last_wall"] is not None and monotonic >= float(row["last_mono"]):
                delta_wall = wall - float(row["last_wall"])
                delta_mono = monotonic - float(row["last_mono"])
                jump = abs(delta_wall - delta_mono) > 5
                if jump and pause_until > float(row["last_wall"]):
                    # Never expire a pause early when the wall clock jumps forward.
                    remaining = max(0.0, pause_until - float(row["last_wall"]) - delta_mono)
                    pause_until = wall + remaining
            requests = self.connection.execute(
                "SELECT * FROM control_requests WHERE acknowledged IS NULL ORDER BY id"
            ).fetchall()
            cancelled = jump
            ids = []
            for request in requests:
                command = request["command"]
                if command == "pause":
                    pause_until = max(wall, float(request["created"])) + float(request["duration"])
                elif command == "resume":
                    pause_until = 0
                cancelled = True
                ids.append(int(request["id"]))
                self.connection.execute(
                    "UPDATE control_requests SET acknowledged=? WHERE id=?", (wall, request["id"])
                )
            self.connection.execute(
                "UPDATE control_state SET pause_until=?,last_wall=?,last_mono=? WHERE id=1",
                (pause_until, wall, monotonic),
            )
            self.connection.commit()
        except BaseException:
            self.connection.rollback()
            raise
        return Controls(pause_until, cancelled, tuple(ids), jump)

    def add_sample(self, batch: SampleBatch, detection: Detection, state: str) -> None:
        minute = int(batch.ts // 60) * 60
        if self.minute is not None and self.minute != minute:
            self.flush_samples()
        self.minute = minute
        self.pending.append((batch, detection, state))

    def flush_samples(self) -> None:
        if not self.pending or self.minute is None:
            return
        valid = [item for item in self.pending if item[1].known]
        if valid:
            all_gpus = [g for batch, _, _ in valid for g in batch.gpus]
            nets = [d.net_mbps for _, d, _ in valid if d.net_mbps is not None]
            with self.connection:
                self.connection.execute(
                    """INSERT INTO samples VALUES (?,?,?,?,?,?,?,?)
                    ON CONFLICT(ts) DO UPDATE SET
                      gpu_count=MAX(samples.gpu_count,excluded.gpu_count),
                      avg_util=(samples.avg_util*samples.sample_count+
                        excluded.avg_util*excluded.sample_count)/
                        (samples.sample_count+excluded.sample_count),
                      max_util=MAX(samples.max_util,excluded.max_util),
                      mem_used_mb=(samples.mem_used_mb*samples.sample_count+
                        excluded.mem_used_mb*excluded.sample_count)/
                        (samples.sample_count+excluded.sample_count),
                      net_mbps=(samples.net_mbps*samples.sample_count+
                        excluded.net_mbps*excluded.sample_count)/
                        (samples.sample_count+excluded.sample_count),
                      state=excluded.state,
                      sample_count=samples.sample_count+excluded.sample_count""",
                    (
                        self.minute,
                        max(len(b.gpus) for b, _, _ in valid),
                        sum(g.util_gpu for g in all_gpus) / len(all_gpus),
                        max(g.util_gpu for g in all_gpus),
                        sum(sum(g.mem_used_mb for g in b.gpus) for b, _, _ in valid) / len(valid),
                        sum(nets) / len(nets) if nets else None,
                        self.pending[-1][2],
                        len(valid),
                    ),
                )
                for uuid in {g.uuid for g in all_gpus}:
                    group = [g for g in all_gpus if g.uuid == uuid]
                    # Per-GPU classification follows the configured detector thresholds,
                    # supplied as a classification flag in batch metadata by the daemon.
                    flags = [
                        b.metadata.get(f"idle:{uuid}") == "true"
                        for b, _, _ in valid
                        if any(g.uuid == uuid for g in b.gpus)
                    ]
                    self.connection.execute(
                        """INSERT INTO gpu_sample_minutes VALUES (?,?,?,?,?,?,?,?)
                        ON CONFLICT(ts,uuid) DO UPDATE SET
                          gpu_index=excluded.gpu_index,
                          avg_util=(gpu_sample_minutes.avg_util*gpu_sample_minutes.sample_count+
                            excluded.avg_util*excluded.sample_count)/
                            (gpu_sample_minutes.sample_count+excluded.sample_count),
                          max_util=MAX(gpu_sample_minutes.max_util,excluded.max_util),
                          mem_used_mb=(gpu_sample_minutes.mem_used_mb*gpu_sample_minutes.sample_count+
                            excluded.mem_used_mb*excluded.sample_count)/
                            (gpu_sample_minutes.sample_count+excluded.sample_count),
                          idle_fraction=(gpu_sample_minutes.idle_fraction*
                            gpu_sample_minutes.sample_count+excluded.idle_fraction*
                            excluded.sample_count)/
                            (gpu_sample_minutes.sample_count+excluded.sample_count),
                          sample_count=gpu_sample_minutes.sample_count+excluded.sample_count""",
                        (
                            self.minute,
                            uuid,
                            group[0].index,
                            sum(g.util_gpu for g in group) / len(group),
                            max(g.util_gpu for g in group),
                            sum(g.mem_used_mb for g in group) / len(group),
                            sum(flags) / len(flags),
                            len(group),
                        ),
                    )
        self.pending.clear()

    def cleanup(self, before: float) -> None:
        with self.connection:
            for table in ("samples", "gpu_sample_minutes", "events"):
                self.connection.execute(f"DELETE FROM {table} WHERE ts<?", (before,))
            self.connection.execute("DELETE FROM diagnosis_windows WHERE end<?", (before,))
            self.connection.execute("DELETE FROM attribution_minutes WHERE end<?", (before,))
            self.connection.execute(
                "DELETE FROM notification_attempts WHERE idle_period_id IN "
                "(SELECT id FROM idle_periods WHERE end<?)",
                (before,),
            )
            self.connection.execute("DELETE FROM idle_periods WHERE end<?", (before,))
            self.connection.execute(
                "DELETE FROM stop_actions WHERE requested_at<? "
                "AND COALESCE(accepted_at+savings_cap_hours*3600,requested_at)<?",
                (before, before),
            )
            self.connection.execute("DELETE FROM control_requests WHERE acknowledged<?", (before,))
