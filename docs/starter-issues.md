# Starter contributions

These are real, open GitHub tickets created for the 0.1.0 release. The repository is private, so contributors need access. Each ticket carries the `good first issue` label and explicit acceptance checks; none needs cloud credentials.

| Ticket | Bounded contribution | Verification |
| --- | --- | --- |
| [#1 Optional user-level systemd example](https://github.com/MrMithun101/idlestop/issues/1) | Foreground monitor unit and VM-only guide; no default/service installer change | Unit syntax where available, mock start/stop, dry-run safety |
| [#2 Staggered two-GPU scenario](https://github.com/MrMithun101/idlestop/issues/2) | Deterministic workload hand-offs with at least one busy GPU | FakeClock dry-run/enforce assertions; zero machine waste |
| [#3 JSONL log rotation guidance](https://github.com/MrMithun101/idlestop/issues/3) | User-operated rotation and follower behavior | Synthetic append/rotate/append, permissions and follow limits |
| [#4 Validated PromQL examples](https://github.com/MrMithun101/idlestop/issues/4) | Cost/health rules respecting unknowns, resets and priced subtotals | Official promtool with synthetic fresh/stale/unpriced/reset data |

Read [CONTRIBUTING.md](../CONTRIBUTING.md) before starting. A ticket describes future work; listing it does not claim its feature is implemented. New provider adapters, including Vast, remain separate work with official API research and mocked safety tests.
