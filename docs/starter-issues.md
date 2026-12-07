# Completed starter contributions

All four original `good first issue` tickets were implemented, verified and closed in Phase 7. The repository is private, so contributors need access. These closed tickets are useful examples of bounded scope and observable acceptance checks.

| Completed ticket | Implementation | Verification |
| --- | --- | --- |
| [#1 User-level systemd example](https://github.com/MrMithun101/idlestop/issues/1) | [Guarded unit and VM guide](systemd.md) | Real systemd 255 syntax check; two mock foreground starts/SIGTERM cleanup; grace events; enforcing/terminate refusal and fixed-error privacy |
| [#2 Staggered two-GPU workload](https://github.com/MrMithun101/idlestop/issues/2) | [Seeded four-hour scenario](../src/idlestop/data/scenarios/multi_gpu_staggered.yaml) | Stable-UUID hand-offs; dry-run/mocked enforcement never warn/stop; exact zero machine waste and separate partial-GPU findings |
| [#3 JSONL rotation guidance](https://github.com/MrMithun101/idlestop/issues/3) | [Rename/create guide and example](log-rotation.md) | Real non-root logrotate; append/rotate/append; old writer/follower preserved; restarted reader sees new file |
| [#4 PromQL cost and health examples](https://github.com/MrMithun101/idlestop/issues/4) | [Rules and query guide](promql.md) | Five recording rules and seven official promtool cases, rootless with no external runtime network |

See the [Phase 7 report](reports/phase-7.md) for commands, actual test results, CI links and limitations. Read [CONTRIBUTING.md](../CONTRIBUTING.md) before proposing another bounded change. Vast is separate Phase 8 work with official API research and mocked safety tests; it was not one of these starter tickets. No systemd service, rotation schedule, Prometheus rules or package release is installed/published automatically by these examples.
