# Contributing to idlestop

Start with an open issue or propose a bounded change; the original [four starter issues](docs/starter-issues.md) are now completed examples. The [good first issue label](https://github.com/MrMithun101/idlestop/labels/good%20first%20issue) includes their closed history. This repository is currently private; contributors need repository access. Describe the behavior you want and the smallest useful change before expanding scope. Linux is the production target; macOS can develop and run every offline demo without a GPU. Python 3.9–3.12 are tested.

## Set up

From your checkout:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[dev]'
idlestop demo --seconds 0 --price 2
```

The hypothetical $2/hour demo should show $15.00 estimated qualified-idle waste and $14.67 estimated would-have-saved. It does not contact providers, send notifications, run hooks or read GPU hardware. Do not use valuable cloud resources or credentials to run tests.

## Check a change

```sh
ruff check src tests scripts
ruff format --check src tests scripts
mypy --strict src/
pytest --cov=idlestop --cov-report=term-missing
coverage report --include='src/idlestop/detector.py' --fail-under=85
coverage report --include='src/idlestop/policy.py' --fail-under=85
coverage report --include='src/idlestop/cost.py' --fail-under=85
python -m build
```

CI requires at least 75% overall branch coverage and 85% separately for detector, policy and cost. Use `FakeClock` for elapsed behavior and deterministic YAML scenarios. Test meaningful changes and boundaries; documentation-only edits usually need command/link checks rather than tests that duplicate prose. Keep small commits and explain what changed, why, validation, and material limits in your PR.

Rootless acceptance, with Docker available:

```sh
docker build -f tests/integration/Dockerfile -t idlestop-test .
docker run --rm --network none --cap-drop ALL --security-opt no-new-privileges idlestop-test
```

[Actual Prometheus scrape acceptance](docs/exporter.md#reproduce-the-actual-scrape-acceptance) and [release acceptance](docs/releasing.md) have their own commands. Build-time dependency downloads are permitted; tests must not call real provider APIs or send external notifications. The rootless runtime disables external networking. Keep smoke results separate from physical GPU validation or long-duration CPU measurements.

## Safety and privacy rules

- Dry run by default; explicit enforcement, a warning and cancellation window precede any stop.
- Every assigned GPU must be observed and idle. Unknown data protects work. Never loosen this to make a scenario pass.
- Hook failure aborts by default. Recheck telemetry and controls before every action/retry. Termination requires both config and CLI acknowledgement.
- Mock cloud HTTP, authentication, SDKs and notifications. `test-stop` runs the real configured hook, so never treat it as a harmless general test command.
- No telemetry, secrets in fixtures, full command lines in stored findings, usernames in history, or UID labels in metrics. Numeric UID attribution remains opt-in.
- Verify new third-party API behavior against current official documentation and link exact sources in code and the decision log. Do not infer stop semantics from an endpoint name.

See [safety](docs/safety.md), [provider boundaries](docs/providers.md), [configuration](docs/configuration.md), [cost definitions](docs/costs.md), [metrics API](docs/exporter.md) and [attribution](docs/attribution.md) before changing those contracts. Significant product decisions belong in `DECISIONS.md` in plain English. Preserve report JSON compatibility and the stable metrics API or explicitly propose a versioned change.

## Reporting problems

Use the bug template with version, OS, Python, backend and redacted reproduction steps. Never attach your API keys, webhook URLs, ntfy topic, unredacted config/environment, database or raw hook output. Describe an unsafe action promptly in a private issue while the repository is private. Maintainers should establish a private security reporting channel before making the repository public; no unverified security email is advertised here.

## License and release

Contributions use the repository's [MIT license](LICENSE). [CHANGELOG.md](CHANGELOG.md) records user-visible changes. Only maintainers dispatch the [trusted publishing workflow](docs/releasing.md); normal pushes, PRs and tags never publish packages. Do not put package-index credentials in a PR.

Optional operator examples have their own verification: [user systemd service](docs/systemd.md#offline-verification). These checks never install or enable a service.

[JSONL rotation verification](docs/log-rotation.md#verify-the-boundary-without-real-resources) exercises real appends and CLI descriptor behavior. Linux CI also runs the real logrotate tool as an ordinary container user.

[PromQL rule verification](docs/promql.md#what-is-actually-tested) uses official promtool and synthetic time series, including unknown prices, stale data and counter epochs. It adds no runtime Python dependency.
