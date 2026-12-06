# idlestop

At a hypothetical $2/hour, eight forgotten GPU hours cost an estimated $16.
idlestop watches your rented GPU, warns when it sits idle, and can stop the machine before it wastes more money.

**Status: Phase 0 — plan awaiting approval.** There is no installable implementation yet.

- [Original build specification](docs/build-spec.md)
- [Implementation plan and choices for approval](docs/phase-0-plan.md)
- [Decision log](DECISIONS.md)
- [Phase 0 report](docs/reports/phase-0.md)

Planned for Linux NVIDIA GPU machines and rootless containers, with a mock backend for development on a Mac without a GPU. Dry run is the default; enforcement will require warning, a cancel window, and the safety checks in the specification. No telemetry.

Licensed under the [MIT License](LICENSE), confirmed by Mithun on December 6, 2026.
