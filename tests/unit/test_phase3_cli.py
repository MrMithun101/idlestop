from dataclasses import replace

import pytest
from typer.testing import CliRunner

from idlestop.cli import app
from idlestop.clock import FakeClock
from idlestop.config import Config, load_config, save_config
from idlestop.daemon import spawn
from idlestop.gpu.mock import MockBackend, load_scenario
from idlestop.host import HostReading
from idlestop.storage import Storage

runner = CliRunner()


@pytest.mark.parametrize(
    "invalid", ["memory", "utilization", "inventory", "process_visibility", "host_visibility"]
)
def test_doctor_reports_failed_gpu_setup_for_unknown_required_evidence(
    tmp_path, monkeypatch, invalid
):
    source = MockBackend(load_scenario("active_training"), FakeClock())

    class Backend:
        def sample(self, ts):
            reading = source.sample(ts)
            if invalid == "process_visibility":
                return replace(reading, process_visibility=False)
            if invalid == "host_visibility":
                return reading
            if invalid == "inventory":
                return replace(reading, expected_uuids=frozenset({"GPU-missing"}))
            gpu = replace(
                reading.samples[0],
                **({"mem_total_mb": 0} if invalid == "memory" else {"util_gpu": float("nan")}),
            )
            return replace(reading, samples=[gpu])

        def close(self):
            source.close()

    save_config(tmp_path, Config(provider="none", detection={"keepalive_processes": ["required"]}))
    monkeypatch.setattr("idlestop.cli.real_backend", Backend)
    if invalid == "host_visibility":
        monkeypatch.setattr(
            "idlestop.cli.HostCollector.collect", lambda *args: HostReading(None, False, False)
        )
    result = runner.invoke(app, ["doctor", "--home", str(tmp_path)])
    assert result.exit_code == 1
    assert ("visibility is unknown" if "visibility" in invalid else "telemetry incomplete") in (
        result.output
    )


def test_start_override_is_per_run_and_configured_enforce_is_honored(tmp_path, monkeypatch):
    calls = []

    class FakeDaemon:
        def __init__(self, home, config, **kwargs):
            calls.append(kwargs)

        def run(self):
            pass

    monkeypatch.setattr("idlestop.cli.Daemon", FakeDaemon)
    config = Config(
        provider="generic", providers={"generic": {"stop_command": "synthetic-command"}}
    )
    save_config(tmp_path, config)
    result = runner.invoke(app, ["start", "--foreground", "--enforce", "--home", str(tmp_path)])
    assert result.exit_code == 0 and "ENFORCING" in result.output
    assert calls[-1]["enforce"] is True
    assert not load_config(tmp_path).enforce


def test_mock_doctor_does_not_probe_real_host_processes_for_keepalive(tmp_path, monkeypatch):
    save_config(tmp_path, Config(detection={"keepalive_processes": ["synthetic-keepalive"]}))
    monkeypatch.setattr(
        "idlestop.cli.HostCollector.collect",
        lambda *args: (_ for _ in ()).throw(AssertionError("mock must not probe host processes")),
    )
    result = runner.invoke(app, ["doctor", "--home", str(tmp_path), "--mock", "active_training"])
    assert result.exit_code == 0, result.output


def test_terminate_ack_never_enables_enforce_by_itself(tmp_path, monkeypatch):
    calls = []

    class FakeDaemon:
        def __init__(self, home, config, **kwargs):
            calls.append(kwargs)

        def run(self):
            pass

    monkeypatch.setattr("idlestop.cli.Daemon", FakeDaemon)
    config = Config(
        provider="generic",
        action={"mode": "terminate"},
        providers={"generic": {"terminate_command": "synthetic-terminate"}},
    )
    save_config(tmp_path, config)
    result = runner.invoke(app, ["start", "--foreground", "--home", str(tmp_path)])
    assert result.exit_code == 2 and not calls
    result = runner.invoke(
        app,
        ["start", "--foreground", "--i-understand-terminate-deletes-data", "--home", str(tmp_path)],
    )
    assert result.exit_code == 0 and "DRY RUN" in result.output
    assert calls[-1]["enforce"] is False and calls[-1]["terminate_ack"] is True


def test_background_spawn_forwards_both_explicit_gates(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(
        "idlestop.daemon.subprocess.Popen", lambda args, **kwargs: calls.append((args, kwargs))
    )
    spawn(tmp_path, None, 2.5, enforce=True, terminate_ack=True)
    args, options = calls[0]
    assert "--enforce" in args and "--i-understand-terminate-deletes-data" in args
    assert args[args.index("--price") + 1] == "2.5"
    assert options["start_new_session"] is True


def test_cancel_is_its_own_durable_control_not_resume(tmp_path, monkeypatch):
    monkeypatch.setattr("idlestop.cli.running_pid", lambda home: 123)
    assert runner.invoke(app, ["cancel", "--home", str(tmp_path)]).exit_code == 0
    db = Storage(tmp_path)
    assert db.connection.execute("SELECT command FROM control_requests").fetchone()[0] == "cancel"
    db.close()


def test_doctor_explicit_provider_checks_only_read_api(tmp_path, monkeypatch, respx_mock):
    save_config(tmp_path, Config(provider="runpod"))
    monkeypatch.setenv("RUNPOD_POD_ID", "synthetic-pod")
    monkeypatch.setenv("RUNPOD_API_KEY", "synthetic-api-key")
    monkeypatch.setattr(
        "idlestop.cli.real_backend",
        lambda: MockBackend(load_scenario("active_training"), FakeClock()),
    )
    route = respx_mock.get("https://api.runpod.io/v2/pods/synthetic-pod").respond(
        200,
        json={"id": "synthetic-pod", "status": "RUNNING", "gpu": {"count": 1}, "actions": ["stop"]},
    )
    result = runner.invoke(app, ["doctor", "--home", str(tmp_path)])
    assert result.exit_code == 0 and route.call_count == 1
    assert "provider_assigned_count_matches" in result.output
    assert "synthetic-api-key" not in result.output
    assert len(respx_mock.calls) == 1


def test_doctor_local_auto_does_not_implicitly_check_credentials(tmp_path, monkeypatch, respx_mock):
    monkeypatch.setenv("RUNPOD_POD_ID", "synthetic-pod")
    monkeypatch.setattr(
        "idlestop.cli.real_backend",
        lambda: MockBackend(load_scenario("active_training"), FakeClock()),
    )
    result = runner.invoke(app, ["doctor", "--home", str(tmp_path)])
    assert result.exit_code == 0 and "--check-provider" in result.output
    assert not respx_mock.calls


def test_init_saves_hook_but_does_not_execute_it(tmp_path):
    marker = tmp_path / "not-executed"
    result = runner.invoke(
        app, ["init", "--yes", "--home", str(tmp_path), "--pre-stop-hook", f"touch '{marker}'"]
    )
    assert result.exit_code == 0 and not marker.exists()
    assert load_config(tmp_path).action.pre_stop_hook == f"touch '{marker}'"


@pytest.mark.parametrize("wait", [False, True])
def test_test_stop_default_is_fast_and_optional_wait_is_forwarded(
    tmp_path, fake_provider, monkeypatch, wait
):
    save_config(tmp_path, Config(provider="runpod"))
    calls = []
    backend = MockBackend(load_scenario("active_training"), FakeClock())
    monkeypatch.setattr("idlestop.cli.real_backend", lambda: backend)
    monkeypatch.setattr("idlestop.cli.select_provider", lambda config: fake_provider())

    def check(home, config, actual_backend, provider, clock, wait_policy, report):
        calls.append(wait_policy)
        report("synthetic provider NOOP; hook execution explicit", True)
        return True

    monkeypatch.setattr("idlestop.testflow.noop_check", check)
    args = ["test-stop", "--home", str(tmp_path)]
    if wait:
        args.append("--wait-cancel-window")
    result = runner.invoke(app, args)
    assert result.exit_code == 0 and calls == [wait]


def test_test_stop_refuses_existing_monitor_before_hook_or_provider(tmp_path, monkeypatch):
    monkeypatch.setattr("idlestop.cli.running_pid", lambda home: 123)
    monkeypatch.setattr(
        "idlestop.cli.real_backend", lambda: (_ for _ in ()).throw(AssertionError())
    )
    result = runner.invoke(app, ["test-stop", "--home", str(tmp_path)])
    assert result.exit_code == 2 and "no check or hook executed" in result.output


def test_test_stop_no_gpu_fails_without_provider_calls(tmp_path, monkeypatch, respx_mock):
    from idlestop.gpu.base import BackendUnavailable

    monkeypatch.setattr(
        "idlestop.cli.real_backend", lambda: (_ for _ in ()).throw(BackendUnavailable("synthetic"))
    )
    result = runner.invoke(app, ["test-stop", "--home", str(tmp_path)])
    assert result.exit_code == 1 and not respx_mock.calls


def test_test_stop_without_provider_preserves_clear_error(tmp_path, monkeypatch, respx_mock):
    from idlestop.providers.base import NoProvider

    monkeypatch.setattr(
        "idlestop.cli.real_backend",
        lambda: MockBackend(load_scenario("active_training"), FakeClock()),
    )
    monkeypatch.setattr("idlestop.cli.select_provider", lambda config: NoProvider())
    result = runner.invoke(app, ["test-stop", "--home", str(tmp_path)])
    assert result.exit_code == 1 and "No local provider selected" in result.output
    assert not respx_mock.calls
