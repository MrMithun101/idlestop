from decimal import Decimal

import pytest
from pydantic import ValidationError

from idlestop.cost import (
    PriceCatalog,
    PriceEntry,
    amount,
    dollars,
    local_provider,
    overlap,
    saved_seconds,
    usd,
    would_have_saved_seconds,
)


def entry(**updates):
    return PriceEntry.model_validate(
        {
            "match": "A100",
            "default": "2",
            "runpod": "1.5",
            "source": "https://example.invalid/pricing",
            "as_of": "2026-12-06",
            "note": "Synthetic test rate, not a provider fact.",
            **updates,
        }
    )


def test_whole_machine_price_precedence_including_zero():
    catalog = PriceCatalog([entry()])
    names = ["A100", "A100"]
    assert catalog.resolve(names, "runpod", 4, 5).hourly == Decimal("4")
    assert catalog.resolve(names, "runpod", None, 5).hourly == Decimal("5")
    assert catalog.resolve(names, "runpod", 0, 5).hourly == 0
    assert catalog.resolve([], "none", 0, None).hourly == 0
    assert catalog.resolve(names, "runpod").hourly == 3
    assert catalog.resolve(names, "aws").hourly == 4


def test_specific_before_default_across_matching_rows():
    catalog = PriceCatalog([entry(runpod=None), entry(default=None)])
    assert catalog.resolve(["A100"], "runpod").hourly == Decimal("1.5")


def test_unknown_missing_mixed_or_ambiguous_rates():
    catalog = PriceCatalog([entry(default=None)])
    assert catalog.resolve(["A100"], "aws").hourly is None
    assert catalog.resolve(["A100", "unknown"], "runpod").hourly is None
    assert catalog.resolve([], "runpod").hourly is None
    ambiguous = PriceCatalog([entry(runpod=1), entry(runpod=2)])
    assert ambiguous.resolve(["A100"], "runpod").hourly is None


def test_heterogeneous_gpu_rates_sum():
    catalog = PriceCatalog([entry(match="A100", runpod=2), entry(match="L40S", runpod=1)])
    quote = catalog.resolve(["A100", "L40S"], "runpod")
    assert quote.hourly == 3 and quote.as_of == ("2026-12-06",)
    assert '"hourly_usd": "3"' in quote.to_json()


@pytest.mark.parametrize(
    "name,rate",
    [
        ("NVIDIA A100-SXM4-80GB", "2.19"),
        ("NVIDIA A100 80GB PCIe", "2.09"),
        ("NVIDIA H100 PCIe", "2.89"),
        ("NVIDIA H100 SXM", "4.39"),
        ("NVIDIA L40S", "1.09"),
        ("NVIDIA A40", "0.59"),
        ("NVIDIA RTX A6000", "0.69"),
        ("NVIDIA GeForce RTX 4090", "0.89"),
    ],
)
def test_verified_bundled_models(name, rate):
    catalog = PriceCatalog.bundled()
    assert catalog.resolve([name], "runpod").hourly == Decimal(rate)
    assert catalog.resolve([name], "aws").hourly is None
    assert catalog.resolve([name], "none").hourly is None
    assert all(
        e.as_of == "2026-12-06" and e.source == "https://www.runpod.io/pricing"
        for e in catalog.entries
    )


def test_do_not_price_wrong_memory_or_variant():
    for name in ("NVIDIA A100-SXM4-40GB", "NVIDIA H100 NVL", "NVIDIA RTX 6000 Ada"):
        assert PriceCatalog.bundled().resolve([name], "runpod").hourly is None


@pytest.mark.parametrize("value", [-1, True, None, float("inf"), float("nan"), "invalid"])
def test_bad_money_rejected(value):
    with pytest.raises(ValueError):
        amount(value)


def test_decimal_math_round_only_at_display_and_unknown_distinction():
    assert dollars(7200, Decimal("1.89")) == Decimal("3.78")
    assert dollars(6600, Decimal("1.89")) == Decimal("3.465")
    assert dollars(10, Decimal("3.6")) == Decimal("0.01")
    assert usd(Decimal("1.005")) == "1.01"
    assert dollars(3600, None) is None and usd(None) is None
    assert dollars(0, None) == 0


def test_cancel_window_and_query_boundary_clipping():
    assert overlap(100, 3700, 1900, 5000) == 1800
    assert would_have_saved_seconds(100, 3700, 600, 0, 5000) == 3000
    assert would_have_saved_seconds(100, 3700, 600, 1900, 5000) == 1800
    assert would_have_saved_seconds(100, 500, 600, 0, 5000) == 0
    with pytest.raises(ValueError):
        overlap(0, float("nan"), 0, 100)


def test_actual_savings_are_capped_and_restart_can_be_unknown():
    assert saved_seconds(100, None) == 43200
    assert saved_seconds(100, 3700) == 3600
    assert saved_seconds(100, 100_000) == 43200
    assert saved_seconds(100, 50) == 0
    with pytest.raises(ValueError):
        saved_seconds(100, None, 0)
    with pytest.raises(ValueError):
        saved_seconds(100, float("nan"))


def test_local_auto_detection_does_not_probe_network():
    assert local_provider("auto", {}) == "none"
    assert local_provider("auto", {"RUNPOD_POD_ID": "test-pod"}) == "runpod"
    assert local_provider("aws", {"RUNPOD_POD_ID": "test-pod"}) == "aws"


@pytest.mark.parametrize(
    "updates",
    [{"match": "["}, {"source": "http://invalid"}, {"as_of": "2026-99-99"}, {"runpod": -1}],
)
def test_invalid_price_provenance_or_rate(updates):
    with pytest.raises(ValidationError):
        entry(**updates)
