"""Real adapter/orchestrator/CLI with synthetic telemetry and intercepted HTTP only."""

import time
from contextlib import closing
from dataclasses import replace
from decimal import Decimal

import httpx
import pytest
from typer.testing import CliRunner

from idlestop.cli import app
from idlestop.clock import FakeClock
from idlestop.config import Config, load_config, save_config
from idlestop.cost import PriceQuote
from idlestop.detector import Detection
from idlestop.enforcement import Enforcement
from idlestop.gpu.mock import MockBackend, load_scenario
from idlestop.providers.select import select_provider
from idlestop.storage import Storage

URL = "https://console.vast.ai/api/v0/instances/123456/"
ROW = {
    "id": 123456,
    "num_gpus": 1,
    "actual_status": "running",
    "intended_status": "running",
    "cur_state": "running",
    "next_state": "running",
    "jupyter_token": "synthetic-response-secret",
    "extra_env": [["PRIVATE", "synthetic-private-env"]],
}
IDLE = Detection(True, True, True, "idle", 1800, 1, 0, 0)
QUOTE = PriceQuote(Decimal("2"), "vast", "synthetic manual rate")


@pytest.fixture
def environment(monkeypatch):
    monkeypatch.delenv("RUNPOD_POD_ID", raising=False)
    monkeypatch.setenv("CONTAINER_ID", "123456")
    monkeypatch.setenv("VAST_CONTAINERLABEL", "synthetic-local-marker")
    monkeypatch.setenv("CLOUD_AUTH", "synthetic-custom-credential")
    return Config(provider="vast", providers={"vast": {"api_key_env": "CLOUD_AUTH"}})


@pytest.fixture
def runtime(tmp_path, environment, inline_worker, respx_mock):
    read = respx_mock.get(URL).respond(200, json={"instances": ROW})
    action = respx_mock.put(URL).respond(200, json={"success": True})
    db = Storage(tmp_path)
    clock = FakeClock()
    environment.enforce = True
    engine = Enforcement(
        environment, select_provider(environment), db, clock, None, [], inline_worker()
    )

    def tick(at, detection=IDLE, cancel=False, uuids=None):
        clock.sleep(at - clock.monotonic())
        engine.tick(detection, ["GPU-0"] if uuids is None else uuids, QUOTE, cancel)

    yield engine, clock, db, read, action, tick
    engine.close()
    db.close()


@pytest.mark.parametrize("mode", ["stop", "terminate"])
def test_complete_warning_preflight_dispatch_and_capped_acceptance(runtime, mode, respx_mock):
    engine, clock, db, read, action, tick = runtime
    engine.config.action.mode = mode
    engine.provider.mode = mode
    if mode == "terminate":
        action = respx_mock.delete(URL).respond(200, json={"success": True})
    tick(0)
    tick(599)
    assert engine.state.value == "WARNING" and not action.called
    for at in range(600, 605):
        tick(at)
    assert engine.state.value == "STOPPED" and action.call_count == 1
    assert read.call_count == 2  # Initial check plus fresh post-countdown preflight.
    actions = db.stop_estimates(0, clock.time() + 1)
    assert len(actions) == 1 and actions[0]["status"] == "accepted"
    assert actions[0]["savings_cap_hours"] == 12
    audit = (db.home / "events.jsonl").read_text()
    assert "request accepted" in audit.lower() and "unconfirmed" in audit
    for secret in (
        "synthetic-custom-credential",
        "synthetic-response-secret",
        "synthetic-private-env",
    ):
        assert secret not in audit


@pytest.mark.parametrize("at", [599, 600, 601, 602, 603])
@pytest.mark.parametrize("cause", ["activity", "unknown", "cancel"])
def test_cancel_or_activity_at_each_boundary_prevents_vast_mutation(runtime, at, cause):
    engine, clock, db, read, action, tick = runtime
    tick(0)
    for step in (600, 601, 602):
        if step < at:
            tick(step)
    detection = IDLE
    if cause in ("activity", "unknown"):
        detection = replace(IDLE, current_idle=False, known=cause != "unknown")
    tick(at, detection, cause == "cancel")
    assert engine.state.value == "ACTIVE" and not action.called
    assert not db.stop_estimates(0, clock.time() + 1)


def test_pause_queued_after_fresh_sample_is_drained_before_vast_dispatch(runtime):
    engine, clock, db, read, action, tick = runtime
    for at in (0, 600, 601, 602):
        tick(at)
    db.request("pause", clock.time(), 7200)
    tick(603)
    assert engine.state.value == "ACTIVE" and not action.called


def test_assignment_change_after_warning_blocks_mutation(runtime):
    engine, clock, db, read, action, tick = runtime
    tick(0)
    read.respond(200, json={"instances": {**ROW, "num_gpus": 2}})
    for at in range(600, 605):
        tick(at)
    assert engine.state.value == "STOP_FAILED" and not action.called
    assert not db.stop_estimates(0, clock.time() + 1)


def test_missing_assignment_requires_independent_full_uuid_declaration(
    tmp_path, environment, inline_worker, respx_mock
):
    respx_mock.get(URL).respond(200, json={"instances": {**ROW, "num_gpus": None}})
    for declared in ([], ["GPU-0"]):
        environment.action.full_machine_gpu_uuids = declared
        with closing(Storage(tmp_path / str(len(declared)))) as db:
            engine = Enforcement(
                environment,
                select_provider(environment),
                db,
                FakeClock(),
                None,
                [],
                inline_worker(),
            )
            try:
                engine.tick(IDLE, ["GPU-0"], QUOTE, False)
                assert engine.state.value == ("WARNING" if declared else "ACTIVE")
            finally:
                engine.close()


def test_unknown_delivery_rechecks_and_reconciles_without_second_put(runtime):
    engine, clock, db, read, action, tick = runtime

    def delivered_but_timed_out(request):
        read.respond(200, json={"instances": {**ROW, "intended_status": "stopped"}})
        raise httpx.ReadTimeout("synthetic-private-error")

    action.mock(side_effect=delivered_but_timed_out)
    tick(0)
    for at in range(600, 615):
        tick(at)
    assert engine.state.value == "STOPPED" and action.call_count == 1
    assert read.call_count == 3
    estimates = db.stop_estimates(0, clock.time() + 1)
    assert len(estimates) == 1 and estimates[0]["status"] == "accepted"
    assert "previous_request_observed_intended_stopped" in (db.home / "events.jsonl").read_text()


def test_transient_failure_has_three_attempts_each_with_fresh_get(runtime, respx_mock):
    engine, clock, db, read, action, tick = runtime
    action.respond(503, json={"success": False, "msg": "synthetic-private-error"})
    tick(0)
    for at in range(600, 630):
        tick(at)
    assert engine.state.value == "STOP_FAILED" and action.call_count == 3
    assert [call.request.method for call in respx_mock.calls] == [
        "GET",
        "GET",
        "PUT",
        "GET",
        "PUT",
        "GET",
        "PUT",
    ]
    assert not db.stop_estimates(0, clock.time() + 1)
    assert "synthetic-private-error" not in (db.home / "events.jsonl").read_text()


def test_activity_during_retry_prevents_another_put(runtime):
    engine, clock, db, read, action, tick = runtime
    action.mock(side_effect=httpx.ReadTimeout("synthetic"))
    tick(0)
    for at in range(600, 605):
        tick(at)
    tick(605, replace(IDLE, current_idle=False))
    tick(606, replace(IDLE, current_idle=False))
    assert engine.state.value == "ACTIVE" and action.call_count == 1


def test_denied_action_is_not_retried_or_counted_as_savings(runtime):
    engine, clock, db, read, action, tick = runtime
    action.respond(403, json={"success": False})
    tick(0)
    for at in range(600, 620):
        tick(at)
    assert engine.state.value == "STOP_FAILED" and action.call_count == 1
    assert not db.stop_estimates(0, clock.time() + 1)


@pytest.mark.parametrize("success", [True, False])
def test_real_hook_redacts_custom_credential_and_failure_aborts(runtime, success):
    engine, clock, db, read, action, tick = runtime
    engine.config.action.pre_stop_hook = 'printf "%s" "$CLOUD_AUTH"; exit ' + (
        "0" if success else "7"
    )
    tick(0)
    tick(600)
    deadline = time.monotonic() + 5
    while engine.state.value in ("PRE_STOP_HOOK", "STOPPING") and time.monotonic() < deadline:
        time.sleep(0.01)
        tick(clock.monotonic() + 1)
    assert engine.state.value == ("STOPPED" if success else "ACTIVE")
    assert action.call_count == int(success)
    audit = (db.home / "events.jsonl").read_text()
    assert "synthetic-custom-credential" not in audit and "[REDACTED]" in audit


@pytest.mark.parametrize("mode", ["stop", "terminate"])
def test_cli_noop_runs_real_hook_and_only_gets_with_redaction(
    tmp_path, environment, monkeypatch, respx_mock, mode
):
    environment.action.mode = mode
    checkpoint = tmp_path / "checkpoint"
    environment.action.pre_stop_hook = f'printf saved > "{checkpoint}"; printf "%s" "$CLOUD_AUTH"'
    save_config(tmp_path, environment)
    respx_mock.get(URL).respond(200, json={"instances": ROW})
    monkeypatch.setattr(
        "idlestop.cli.real_backend",
        lambda: MockBackend(load_scenario("active_training"), FakeClock()),
    )
    result = CliRunner().invoke(app, ["test-stop", "--home", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert "skipped in NOOP only" in result.output and "dry=True" in result.output
    assert checkpoint.read_text() == "saved"
    assert len(respx_mock.calls) == 3 and all(c.request.method == "GET" for c in respx_mock.calls)
    assert "synthetic-custom-credential" not in (tmp_path / "events.jsonl").read_text()
    assert "synthetic-custom-credential" not in result.output


def test_cli_init_is_local_only_and_mock_doctor_has_no_cloud_traffic(
    tmp_path, environment, monkeypatch, respx_mock
):
    monkeypatch.setattr(
        "idlestop.cli.real_backend",
        lambda: MockBackend(load_scenario("active_training"), FakeClock()),
    )
    runner = CliRunner()
    result = runner.invoke(app, ["init", "--home", str(tmp_path), "--yes"])
    assert result.exit_code == 0, result.output
    config = load_config(tmp_path)
    assert config.provider == "vast" and not config.enforce and config.price_per_hour is None
    assert "Vast.ai detected" in result.output and not respx_mock.calls
    assert "synthetic-custom-credential" not in (tmp_path / "config.yaml").read_text()
    result = runner.invoke(
        app, ["doctor", "--home", str(tmp_path), "--mock", "active_training", "--check-provider"]
    )
    assert result.exit_code == 0, result.output
    assert not respx_mock.calls


def test_cli_doctor_checks_vast_read_access_and_inventory_only(
    tmp_path, environment, monkeypatch, respx_mock
):
    save_config(tmp_path, environment)
    monkeypatch.setattr(
        "idlestop.cli.real_backend",
        lambda: MockBackend(load_scenario("active_training"), FakeClock()),
    )
    respx_mock.get(URL).respond(200, json={"instances": ROW})
    result = CliRunner().invoke(app, ["doctor", "--home", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert "read_access_verified" in result.output
    assert len(respx_mock.calls) == 1 and respx_mock.calls[0].request.method == "GET"
    assert "synthetic-response-secret" not in result.output
