"""Offline price resolution and decimal estimates. Never fetch prices at runtime."""

from __future__ import annotations

import json
import math
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Optional

import yaml
from pydantic import Field, field_validator

from idlestop.config import StrictModel

ZERO = Decimal("0")
HOUR = Decimal("3600")
PRICE_FILE = Path(__file__).parent / "data" / "prices.yaml"


def amount(value: object) -> Decimal:
    """Do not import binary floating-point noise into monetary calculations."""
    if isinstance(value, bool):
        raise ValueError("amount must be finite and non-negative")
    try:
        result = Decimal(str(value))
    except ArithmeticError:
        raise ValueError("amount must be finite and non-negative") from None
    if not result.is_finite() or result < 0:
        raise ValueError("amount must be finite and non-negative")
    return result


def usd(value: Decimal | None) -> str | None:
    return None if value is None else str(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def dollars(seconds: float, hourly: Decimal | None) -> Decimal | None:
    duration = amount(seconds)
    if duration == 0:
        return ZERO
    return None if hourly is None else duration * amount(hourly) / HOUR


def overlap(start: float, end: float, since: float, until: float) -> float:
    if not all(math.isfinite(t) for t in (start, end, since, until)):
        raise ValueError("timestamps must be finite")
    return max(0.0, min(end, until) - max(start, since))


def would_have_saved_seconds(
    start: float, end: float, cancel_window: float, since: float, until: float
) -> float:
    return overlap(start + float(amount(cancel_window)), end, since, until)


def saved_seconds(stopped: float, restarted: float | None, cap_hours: float = 12) -> float:
    cap = float(amount(cap_hours)) * 3600
    if cap <= 0 or not math.isfinite(stopped):
        raise ValueError("positive savings cap and finite stop time required")
    if restarted is None:
        return cap
    if not math.isfinite(restarted):
        raise ValueError("restart time must be finite")
    return min(cap, max(0.0, restarted - stopped))


@dataclass(frozen=True)
class PriceQuote:
    hourly: Decimal | None
    provider: str
    source: str
    as_of: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, object]:
        return {
            "hourly_usd": None if self.hourly is None else str(self.hourly),
            "provider": self.provider,
            "source": self.source,
            "as_of": list(self.as_of),
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), allow_nan=False)


class PriceEntry(StrictModel):
    match: str
    default: Optional[Decimal] = Field(None, ge=0)
    runpod: Optional[Decimal] = Field(None, ge=0)
    aws: Optional[Decimal] = Field(None, ge=0)
    gcp: Optional[Decimal] = Field(None, ge=0)
    vast: Optional[Decimal] = Field(None, ge=0)
    source: str
    as_of: str
    note: str

    @field_validator("match")
    @classmethod
    def pattern(cls, value: str) -> str:
        try:
            re.compile(value)
        except re.error:
            raise ValueError("invalid GPU price pattern") from None
        return value

    @field_validator("source")
    @classmethod
    def source_url(cls, value: str) -> str:
        if not value.startswith("https://"):
            raise ValueError("price source must be an HTTPS documentation URL")
        return value

    @field_validator("as_of")
    @classmethod
    def verified_date(cls, value: str) -> str:
        date.fromisoformat(value)
        return value


def local_provider(setting: str, environ: Mapping[str, str] | None = None) -> str:
    """Resolve local runtime markers only; no metadata or credential traffic."""
    if setting != "auto":
        return setting
    env = os.environ if environ is None else environ
    if env.get("RUNPOD_POD_ID"):
        return "runpod"
    from idlestop.providers.vast import locally_detected

    return "vast" if locally_detected(env) else "none"


class PriceCatalog:
    def __init__(self, entries: list[PriceEntry]) -> None:
        self.entries = entries

    @classmethod
    def bundled(cls) -> PriceCatalog:
        # Source and verification date are required per entry. In particular,
        # RunPod Pods estimates must not be used as AWS/GCP/default VM prices.
        # https://www.runpod.io/pricing (Pods section, verified 2026-12-06)
        data: object = yaml.safe_load(PRICE_FILE.read_text())
        if not isinstance(data, list):
            raise ValueError("price catalog must be a list")
        return cls([PriceEntry.model_validate(entry) for entry in data])

    def resolve(
        self,
        names: list[str],
        provider: str,
        cli_price: float | None = None,
        config_price: float | None = None,
    ) -> PriceQuote:
        if cli_price is not None:
            return PriceQuote(amount(cli_price), provider, "CLI --price (whole machine)")
        if config_price is not None:
            return PriceQuote(
                amount(config_price), provider, "config.price_per_hour (whole machine)"
            )
        rates: list[Decimal] = []
        sources: set[str] = set()
        dates: set[str] = set()
        for name in names:
            matches = [entry for entry in self.entries if re.search(entry.match, name)]
            specific = [
                (entry, getattr(entry, provider, None))
                for entry in matches
                if provider in ("runpod", "aws", "gcp", "vast")
            ]
            candidates = [(entry, rate) for entry, rate in specific if rate is not None]
            if not candidates:
                candidates = [
                    (entry, entry.default) for entry in matches if entry.default is not None
                ]
            values = {amount(rate) for _, rate in candidates}
            if len(values) != 1:
                return PriceQuote(
                    None, provider, "Unknown or ambiguous GPU price; set --price or price_per_hour"
                )
            rates.append(next(iter(values)))
            sources.update(entry.source for entry, _ in candidates)
            dates.update(entry.as_of for entry, _ in candidates)
        if not rates:
            return PriceQuote(None, provider, "No GPU inventory; set --price or price_per_hour")
        return PriceQuote(
            sum(rates, ZERO),
            provider,
            "Per-GPU published estimate: " + ", ".join(sorted(sources)),
            tuple(sorted(dates)),
        )
