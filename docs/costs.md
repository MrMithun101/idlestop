# Estimated costs and report contract — Phase 5

Prices are USD/hour. All dollar figures are **estimated**, including values derived from a user-supplied rate. The tool does not inspect your bill, taxes, storage usage, discounts, or future restart plans.

## Price resolution

1. `start --price` / `demo --price`: explicit whole-machine rate.
2. `price_per_hour` in config: whole-machine rate.
3. A provider-specific matching row in the offline catalog, then its explicit default if present.
4. Unknown: show hours and explain how to supply a rate.

Overrides include the whole machine and are never multiplied by GPU count. Table prices are per GPU; matching GPU rates are summed, equivalent to multiplying on a homogeneous machine. If any model is unpriced or a matching rate is ambiguous, the machine rate is unknown. Zero is a valid explicit rate.

[data/prices.yaml](../src/idlestop/data/prices.yaml) contains eight RunPod model/variant estimates verified from the Pods hourly section of the [official pricing page](https://www.runpod.io/pricing) on 2026-12-06. `as_of` is the verification day, not a guaranteed future price. Cloud/region/availability and storage can differ. Serverless/Cluster rates are not used. No AWS, GCP, Vast, generic, or default rate is inferred from these entries. Set your actual whole-machine rate when known. Runtime never fetches pricing.

For `provider: auto`, only the documented local RunPod environment signal enables RunPod pricing. A configured `provider: runpod` can select its table estimates without using credentials or calling a provider API. Provider discovery/check traffic follows the separate consent rules in the [provider guide](providers.md); it does not fetch prices.

## Accounting

- **Observed qualification-window rental cost:** window duration × rate. A notification labels this separately; it is not included in qualified-idle waste.
- **Estimated waste:** observed time in IDLE/WARNING × rate. The earlier qualifying window is excluded.
- **Estimated would-have-saved:** dry-run observed idle time beyond `idle start + recorded cancel_window` × rate. Assumes a hypothetical safety hook and provider stop succeed; no hook/stop is attempted to obtain this estimate.
- **Estimated saved:** a forecast associated with an accepted provider request, using its recorded rate and `savings_cap_hours` (12 by default). Unknown restart uses the full cap; a later observed restart of the same target revises the interval down to that cap. This is not independently verified shutdown or billing savings. Failed/unknown delivery produces no saved estimate.

No 12-hour cap is applied to dry-run waste or would-have-saved time; the cap belongs to accepted-stop savings forecasts. Waste counts IDLE/WARNING only, ending before hook/stop execution. Would-have-saved applies to dry-run periods only. Decimal math multiplies before dividing by 3600, retains precision during accumulation, and rounds half up to cents for presentation. Totals round after summation; individually rounded period rows can differ slightly from the rounded grand total.

Each new idle period records the rate, provider, source/date, cancel window, and cap. Future config/catalog changes do not reprice it. An explicit `report --price` is a labeled what-if, leaving stored snapshots untouched. Legacy Phase 1 periods have no invented rate; use that override if you want a retrospective estimate.

Contiguous known observations advance a persisted endpoint. Gaps, unknown data, and clock jumps do not extend it. Shutdown/restart closes the period at that endpoint, excluding unobserved downtime and the final unobserved polling interval. Reports clip both time and money to their selected range.

Stop forecasts have a separate date rule approved for Phase 3: include the full estimate when its **acceptance timestamp** falls inside the selected report range. They are not split into future observed hours. A request accepted yesterday is outside today's stop estimates even if its cap extends into today. A later observed restart may revise that request's duration, while its historical price stays fixed. The monitor's next start is a conservative observation that the same target is running, not proof of its actual boot time.

## Commands and JSON

```sh
idlestop report
idlestop report --today
idlestop report --week
idlestop report --all --json
idlestop report --all --price 2.50
```

The three range flags are mutually exclusive. Today starts at local midnight on the machine running the CLI, with DST handled by its system timezone. Week is exactly the trailing 168 hours. All means retained history, not deleted data. An empty report does not create a database/home directory.

JSON `schema_version: 2` uses these fields (version 1 was the Phase 2 contract):

| Field | Meaning |
| --- | --- |
| `estimated`, `currency` | Always true and USD |
| `period`, `since`, `until`, `timezone` | Selected range, Unix timestamps, CLI host timezone label |
| `idle_seconds`, `idle_hours` | Qualified observed idle duration inside the range |
| `estimated_waste_dollars` | Rounded USD string; null when positive unpriced idle time contributes |
| `estimated_saved_dollars`, `estimated_saved_seconds` | Capped forecasts for requests accepted inside the range; dollars null when contributing saved time is unpriced |
| `unpriced_saved_seconds`, `priced_saved_subtotal_dollars` | Missing-rate forecast time and explicitly partial priced saved subtotal |
| `stop_estimates` | Accepted requests, observed restart, target, mode, applied rate, original quote/cap, and unconfirmed-shutdown disclaimer |
| `estimated_would_have_saved_dollars`, `would_have_saved_seconds` | Potential estimate after the recorded cancel window |
| `unpriced_idle_seconds`, `priced_waste_subtotal_dollars` | Missing-rate time and explicitly partial priced subtotal |
| `is_what_if`, `price_override_per_hour` | Whether an explicit retrospective price was used |
| `idle_period_count`, `biggest_idle_periods` | Count and up to five largest clipped periods |
| `notes` | Accounting assumptions and missing-price guidance |

Period rows include `enforced`, their applied rate, provider, outcome, hypothetical stop point, and original `historical_price_quote` with provenance, even when a what-if rate is applied. Stop forecasts retain historical provenance too. Rate strings retain their available precision; dollar amounts use two decimal places. Unknown is distinct from a genuine zero; a zero-duration estimate can be zero even when a rate is absent.

At a synthetic $2/hour, the default ten-hour forgotten-training replay has 7.5 qualified idle hours: **$15.00 estimated waste** and **$14.67 estimated would-have-saved**. The last unobserved ten-second polling interval is excluded. These are fixture arithmetic, not a claim about a provider's bill.

The fake-provider enforced replay instead records a ten-minute WARNING interval: **$0.33 estimated waste**, **$24.00 capped accepted-request forecast**, and **$0.00 dry-run would-have-saved**. The $24 assumes the full unknown-restart cap, not twelve hours of externally observed shutdown. If that same target is next observed running one hour after acceptance, the estimate becomes $2.00. Real providers are never stopped by replay tests or the accelerated demo.

## Separate partial-GPU allocation

Phase 4 findings price observed GPU-idle time **alongside a busy peer** using the recorded whole-machine hourly rate divided equally by the recorded GPU count. This comparison allocation is separate from all machine totals above; it is not added to waste or saved/potential dollars. It is not guaranteed smaller-instance savings or a marginal provider GPU price, especially for heterogeneous machines.

The divisor requires verified assigned inventory: a current successful enforcement provider check with matching count, or an independently configured full-machine UUID declaration. Diagnosis makes no extra cloud calls. Unverified containers get time findings but no dollar allocation, even under a price override. Verified-but-unpriced and unverified-inventory time remain distinct, with a separate verified priced subtotal. Historical quotes/counts remain recorded under what-if pricing.

At $2/hour, the full six-hour two-GPU partial fixture has **$0.00 machine waste** and **$5.92 separate estimated allocation** for GPU1 across 71 complete diagnosis windows. Unfinished windows contribute no diagnosis allocation. Date boundaries prorate completed-window aggregates and explicitly label the approximation; finding qualification still refers to the original full window. See [diagnosis](diagnosis.md) for the additive report JSON fields, rule snapshots, evidence and allocation provenance.

## Persistent metrics and user shares

The [exporter](exporter.md) has separate monotonic counters beginning at its explicitly exposed Phase 5 epoch. Retention/date filters do not reset them, and no earlier/deleted history is backfilled. They accumulate the same qualified observed idle intervals and historical rates; all ten cost scenarios assert matching machine totals. Unpriced lifetime idle omits the full dollar-total sample while preserving a separately named priced subtotal and unpriced seconds. A report `--price` never modifies those counters. Accepted stop requests are counted once, without claiming confirmed shutdown.

Opt-in [UID attribution](attribution.md) instead shares raw observed GPU-idle holder time, including grace/pause time before qualification. It has no dollar field and changes none of the machine totals, partial-GPU comparison allocations or price snapshots. Memory-time is evidence, not a price weight or invoice.
