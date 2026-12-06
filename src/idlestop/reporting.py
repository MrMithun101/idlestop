"""Report stored observations without repricing history or extending stale heartbeats."""

from __future__ import annotations

import json
import math
import time
from typing import Literal

from idlestop.attribution import summarize_attribution
from idlestop.cost import (
    ZERO,
    amount,
    dollars,
    overlap,
    saved_seconds,
    usd,
    would_have_saved_seconds,
)
from idlestop.diagnosis_reporting import summarize_diagnoses
from idlestop.storage import Storage

Period = Literal["today", "week", "all"]


def report_window(period: Period, now: float) -> tuple[float, float]:
    if not math.isfinite(now) or now < 0:
        raise ValueError("report time must be a finite Unix timestamp")
    if period == "all":
        return 0.0, now
    if period == "week":
        return max(0.0, now - 168 * 3600), now
    local = time.localtime(now)
    # mktime's -1 DST flag resolves midnight in the host timezone rather than
    # assuming the current UTC offset also applied before a DST transition.
    midnight = time.mktime((local.tm_year, local.tm_mon, local.tm_mday, 0, 0, 0, 0, 0, -1))
    return max(0.0, midnight), now


def build_report(
    database: Storage | None,
    period: Period = "today",
    now: float | None = None,
    price_override: float | None = None,
    *,
    include_findings: bool = True,
    include_attribution: bool = True,
) -> dict[str, object]:
    at = time.time() if now is None else now
    since, until = report_window(period, at)
    override = None if price_override is None else amount(price_override)
    rows = [] if database is None else database.periods(since, until)
    total_seconds = 0.0
    hypothetical_seconds = 0.0
    unpriced_seconds = 0.0
    waste_subtotal = ZERO
    hypothetical_subtotal = ZERO
    hypothetical_unpriced = False
    periods: list[dict[str, object]] = []
    for row in rows:
        start = float(str(row["start"]))
        end_value = row["end"] if row["end"] is not None else row["observed_until"]
        end = start if end_value is None else min(at, float(str(end_value)))
        seconds = overlap(start, end, since, until)
        rate = override
        if rate is None and row["price_per_hour"] is not None:
            rate = amount(row["price_per_hour"])
        hypothetical = (
            would_have_saved_seconds(start, end, float(str(row["cancel_window"])), since, until)
            if not row["enforced"]
            else 0.0
        )
        wasted = dollars(seconds, rate)
        potential = dollars(hypothetical, rate)
        total_seconds += seconds
        hypothetical_seconds += hypothetical
        if wasted is None:
            unpriced_seconds += seconds
        else:
            waste_subtotal += wasted
        if potential is None:
            hypothetical_unpriced = True
        else:
            hypothetical_subtotal += potential
        historical_quote = None
        if row["price_metadata"] is not None:
            historical_quote = json.loads(str(row["price_metadata"]))
        periods.append(
            {
                "id": row["id"],
                "start": max(start, since),
                "end": min(end, until),
                "idle_seconds": seconds,
                "idle_hours": seconds / 3600,
                "estimated_waste_dollars": usd(wasted),
                "estimated_would_have_saved_dollars": usd(potential),
                "price_per_hour": None if rate is None else str(rate),
                "price_basis": "what-if CLI override"
                if override is not None
                else "historical snapshot",
                "historical_price_quote": historical_quote,
                "enforced": bool(row["enforced"]),
                "provider": row["provider"],
                "outcome": row["outcome"],
                "hypothetical_stop_at": start + float(str(row["cancel_window"])),
            }
        )
    stop_rows = [] if database is None else database.stop_estimates(since, until)
    savings_subtotal = ZERO
    unpriced_savings_seconds = 0.0
    total_savings_seconds = 0.0
    estimates = []
    for action in stop_rows:
        accepted = float(str(action["accepted_at"]))
        restart = (
            None if action["observed_restart"] is None else float(str(action["observed_restart"]))
        )
        seconds = saved_seconds(accepted, restart, float(str(action["savings_cap_hours"])))
        rate = override
        if rate is None and action["price_per_hour"] is not None:
            rate = amount(action["price_per_hour"])
        value = dollars(seconds, rate)
        if value is None:
            unpriced_savings_seconds += seconds
        else:
            savings_subtotal += value
        total_savings_seconds += seconds
        estimates.append(
            {
                "action_id": action["id"],
                "accepted_at": accepted,
                "observed_restart": restart,
                "estimated_saved_seconds": seconds,
                "estimated_saved_dollars": usd(value),
                "provider": action["provider"],
                "target": action["target"],
                "mode": action["mode"],
                "price_per_hour": None if rate is None else str(rate),
                "price_basis": "what-if CLI override"
                if override is not None
                else "historical snapshot",
                "historical_price_quote": None
                if action["price_metadata"] is None
                else json.loads(str(action["price_metadata"])),
                "savings_cap_hours": action["savings_cap_hours"],
                "shutdown_confirmed": False,
                "basis": "capped accepted-request estimate; not verified billing savings",
            }
        )
    notes = [
        "Estimated USD amounts are rounded to cents only for presentation.",
        "Waste counts qualified IDLE/WARNING time, "
        "excluding qualification and hook/stop execution.",
        "Would-have-saved starts after the cancel window; assumes hook and stop success.",
        "Saved estimates use accepted-request time, not verified shutdown/billing; "
        "unknown restart uses the cap.",
        "Stop savings estimates are attributed to acceptance date; "
        "a later observed restart can revise them.",
        "All means retained observations; unknown telemetry and downtime are excluded.",
    ]
    if unpriced_seconds:
        notes.append(
            "Some idle time is unpriced; set report --price for an explicit what-if estimate."
        )
    if override is not None:
        notes.append("What-if prices do not modify stored historical price snapshots.")
    result: dict[str, object] = {
        "schema_version": 2,
        "estimated": True,
        "currency": "USD",
        "period": period,
        "since": since,
        "until": until,
        "timezone": time.strftime("%Z", time.localtime(at)),
        "idle_seconds": total_seconds,
        "idle_hours": total_seconds / 3600,
        "estimated_waste_dollars": None if unpriced_seconds else usd(waste_subtotal),
        "estimated_saved_dollars": None if unpriced_savings_seconds else usd(savings_subtotal),
        "estimated_saved_seconds": total_savings_seconds,
        "unpriced_saved_seconds": unpriced_savings_seconds,
        "priced_saved_subtotal_dollars": usd(savings_subtotal),
        "stop_estimates": estimates,
        "estimated_would_have_saved_dollars": None
        if hypothetical_unpriced
        else usd(hypothetical_subtotal),
        "would_have_saved_seconds": hypothetical_seconds,
        "unpriced_idle_seconds": unpriced_seconds,
        "priced_waste_subtotal_dollars": usd(waste_subtotal),
        "is_what_if": override is not None,
        "price_override_per_hour": None if override is None else str(override),
        "idle_period_count": len(periods),
        "biggest_idle_periods": sorted(
            periods, key=lambda p: float(str(p["idle_seconds"])), reverse=True
        )[:5],
        "notes": notes,
    }
    if include_findings:
        result.update(
            summarize_diagnoses(
                [] if database is None else database.diagnoses(since, until), since, until, override
            )
        )
    if include_attribution:
        result.update(
            summarize_attribution(
                [] if database is None else database.attributions(since, until), since, until
            )
        )
    return result
