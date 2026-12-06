# Estimated costs and report contract — Phase 2

Prices are USD/hour. All dollar figures are **estimated**, including values derived from a user-supplied rate. The tool does not inspect your bill, taxes, storage usage, discounts, or future restart plans.

## Price resolution

1. `start --price` / `demo --price`: explicit whole-machine rate.
2. `price_per_hour` in config: whole-machine rate.
3. A provider-specific matching row in the offline catalog, then its explicit default if present.
4. Unknown: show hours and explain how to supply a rate.

Overrides include the whole machine and are never multiplied by GPU count. Table prices are per GPU; matching GPU rates are summed, equivalent to multiplying on a homogeneous machine. If any model is unpriced or a matching rate is ambiguous, the machine rate is unknown. Zero is a valid explicit rate.

[data/prices.yaml](../src/idlestop/data/prices.yaml) contains eight RunPod model/variant estimates verified from the Pods hourly section of the [official pricing page](https://www.runpod.io/pricing) on 2026-12-06. `as_of` is the verification day, not a guaranteed future price. Cloud/region/availability and storage can differ. Serverless/Cluster rates are not used. No AWS, GCP, Vast, generic, or default rate is inferred from these entries. Set your actual whole-machine rate when known. Runtime never fetches pricing.

For `provider: auto`, only the documented local RunPod environment signal enables RunPod pricing. There is no AWS/GCP metadata request in Phase 2. A configured `provider: runpod` can select its table estimates without using credentials or calling a provider API.

## Accounting

- **Observed qualification-window rental cost:** window duration × rate. A notification labels this separately; it is not included in qualified-idle waste.
- **Estimated waste:** observed time in IDLE (and, in future enforcement, WARNING) × rate. The earlier qualifying window is excluded.
- **Estimated would-have-saved:** observed idle time beyond `idle start + recorded cancel_window` × rate. Assumes the future safety hook and provider stop succeed; no hook/stop is attempted to obtain this estimate.
- **Estimated saved:** zero in Phase 2, because stop actions are unavailable. The cost helper for future actual stops caps stop-to-restart time at `savings_cap_hours` (12 by default), using the cap when restart time is unknown; provider integration waits for Phase 3.

No 12-hour cap is applied to dry-run waste or would-have-saved time; the cap belongs to actual-stop savings. Decimal math multiplies before dividing by 3600, retains precision during accumulation, and rounds half up to cents for presentation. Totals round after summation; individually rounded period rows can differ slightly from the rounded grand total.

Each new idle period records the rate, provider, source/date, cancel window, and cap. Future config/catalog changes do not reprice it. An explicit `report --price` is a labeled what-if, leaving stored snapshots untouched. Legacy Phase 1 periods have no invented rate; use that override if you want a retrospective estimate.

Contiguous known observations advance a persisted endpoint. Gaps, unknown data, and clock jumps do not extend it. Shutdown/restart closes the period at that endpoint, excluding unobserved downtime and the final unobserved polling interval. Reports clip both time and money to their selected range.

## Commands and JSON

```sh
idlestop report
idlestop report --today
idlestop report --week
idlestop report --all --json
idlestop report --all --price 2.50
```

The three range flags are mutually exclusive. Today starts at local midnight on the machine running the CLI, with DST handled by its system timezone. Week is exactly the trailing 168 hours. All means retained history, not deleted data. An empty report does not create a database/home directory.

JSON `schema_version: 1` uses these fields:

| Field | Meaning |
| --- | --- |
| `estimated`, `currency` | Always true and USD |
| `period`, `since`, `until`, `timezone` | Selected range, Unix timestamps, CLI host timezone label |
| `idle_seconds`, `idle_hours` | Qualified observed idle duration inside the range |
| `estimated_waste_dollars` | Rounded USD string; null when positive unpriced idle time contributes |
| `estimated_saved_dollars` | `"0.00"` in Phase 2 |
| `estimated_would_have_saved_dollars`, `would_have_saved_seconds` | Potential estimate after the recorded cancel window |
| `unpriced_idle_seconds`, `priced_waste_subtotal_dollars` | Missing-rate time and explicitly partial priced subtotal |
| `is_what_if`, `price_override_per_hour` | Whether an explicit retrospective price was used |
| `idle_period_count`, `biggest_idle_periods` | Count and up to five largest clipped periods |
| `notes` | Accounting assumptions and missing-price guidance |

Period rows include their applied rate, provider, outcome, hypothetical stop point, and original `historical_price_quote` with provenance, even when a what-if rate is applied. Rate strings retain their available precision; dollar amounts use two decimal places. Unknown is distinct from a genuine zero; a zero-duration estimate can be zero even when a rate is absent.

At a synthetic $2/hour, the default ten-hour forgotten-training replay has 7.5 qualified idle hours: **$15.00 estimated waste** and **$14.67 estimated would-have-saved**. The last unobserved ten-second polling interval is excluded. These are fixture arithmetic, not a claim about a provider's bill.
