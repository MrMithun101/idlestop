import json
import logging
import time

import httpx
import pytest

from idlestop.providers.vast import VastProvider

URL = "https://console.vast.ai/api/v0/instances/123456/"
INSTANCE = {
    "id": 123456,
    "num_gpus": 2,
    "actual_status": "running",
    "intended_status": "running",
    "cur_state": "running",
    "next_state": "running",
}


@pytest.fixture
def provider(monkeypatch):
    monkeypatch.setenv("CONTAINER_ID", "123456")
    monkeypatch.setenv("VAST_CONTAINERLABEL", "synthetic-local-marker")
    monkeypatch.setenv("CONTAINER_API_KEY", "synthetic-vast-key")
    return VastProvider()


def test_read_only_noop_and_pinned_stop(provider, respx_mock, monkeypatch):
    read = respx_mock.get(URL).respond(200, json={"instances": INSTANCE})
    assert provider.detect() and provider.describe() == "Vast.ai instance 123456"
    assert provider.stop(dry=True).success
    assert len(respx_mock.calls) == 1
    monkeypatch.setenv("CONTAINER_ID", "999999")  # Never retarget after construction.
    assert provider.check_credentials().gpu_count == 2
    action = respx_mock.put(URL, json={"state": "stopped"}).respond(200, json={"success": True})
    result = provider.stop()
    assert result.success and not result.confirmed
    assert action.call_count == 1
    assert json.loads(action.calls.last.request.content) == {"state": "stopped"}
    assert read.calls.last.request.headers["Authorization"] == "Bearer synthetic-vast-key"
    assert not read.calls.last.request.url.query
    assert provider.stop().detail == "fresh_preflight_required"


def test_terminate_is_separate_delete(provider, respx_mock):
    provider.mode = "terminate"
    assert not provider.stop().success
    respx_mock.get(URL).respond(200, json={"instances": INSTANCE})
    assert provider.check_credentials().success
    action = respx_mock.delete(URL).respond(200, json={"success": True})
    result = provider.stop()
    assert result.success and not result.confirmed
    assert action.call_count == 1 and not action.calls.last.request.content


@pytest.mark.parametrize(
    "change,detail",
    [
        ({"id": 654321}, "target_identity_mismatch"),
        ({"id": "123456"}, "target_identity_mismatch"),
        ({"id": True}, "target_identity_mismatch"),
        ({"num_gpus": 0}, "assigned_gpu_inventory_unknown"),
        ({"num_gpus": True}, "assigned_gpu_inventory_unknown"),
        ({"num_gpus": "2"}, "assigned_gpu_inventory_unknown"),
        ({"num_gpus": -1}, "assigned_gpu_inventory_unknown"),
        ({"actual_status": "exited"}, "action_not_available_for_local_instance"),
        ({"actual_status": None}, "action_not_available_for_local_instance"),
        ({"intended_status": "stopped"}, "action_not_available_for_local_instance"),
        ({"cur_state": "loading"}, "action_not_available_for_local_instance"),
        ({"next_state": "stopped"}, "action_not_available_for_local_instance"),
    ],
)
def test_bad_target_inventory_or_state_blocks(provider, respx_mock, change, detail):
    respx_mock.get(URL).respond(200, json={"instances": {**INSTANCE, **change}})
    assert provider.check_credentials().detail == detail
    assert provider.stop().detail == "fresh_preflight_required"
    assert all(call.request.method == "GET" for call in respx_mock.calls)


@pytest.mark.parametrize("row", [None, [], [INSTANCE], {}, "invalid"])
def test_single_instance_shape_required(provider, respx_mock, row):
    respx_mock.get(URL).respond(200, json={"instances": row})
    assert not provider.check_credentials().success


def test_missing_inventory_is_not_replaced_by_local_gpu_count(provider, respx_mock, monkeypatch):
    monkeypatch.setenv("GPU_COUNT", "2")
    row = {key: value for key, value in INSTANCE.items() if key != "num_gpus"}
    respx_mock.get(URL).respond(200, json={"instances": row})
    check = provider.check_credentials()
    assert check.success and check.gpu_count is None


@pytest.mark.parametrize("identity", ["", "0", "-1", "01", "1/../2", "١٢", "1\n", "9" * 21])
def test_invalid_local_identity_never_makes_a_request(monkeypatch, respx_mock, identity):
    monkeypatch.setenv("CONTAINER_ID", identity)
    monkeypatch.setenv("VAST_CONTAINERLABEL", "synthetic")
    provider = VastProvider()
    assert not provider.detect()
    assert provider.describe() == "Vast.ai local identity missing or invalid"
    assert provider.check_credentials().detail == "invalid_local_identity"
    assert not respx_mock.calls


@pytest.mark.parametrize("ack", [{}, {"success": False}, {"success": 1}, {"success": "true"}])
def test_invalid_ack_is_unknown_not_success(provider, respx_mock, ack):
    respx_mock.get(URL).respond(200, json={"instances": INSTANCE})
    assert provider.check_credentials().success
    respx_mock.put(URL).respond(200, json=ack)
    result = provider.stop()
    assert not result.success and result.retryable and not result.confirmed


def test_timeout_reconciles_intended_state_without_duplicate_or_shutdown_claim(
    provider, respx_mock
):
    respx_mock.get(URL).respond(200, json={"instances": INSTANCE})
    assert provider.check_credentials().success
    action = respx_mock.put(URL).mock(side_effect=httpx.ReadTimeout("synthetic key reflection"))
    result = provider.stop()
    assert not result.success and result.retryable and result.detail == "timeout_delivery_unknown"
    respx_mock.get(URL).respond(200, json={"instances": {**INSTANCE, "intended_status": "stopped"}})
    assert provider.check_credentials().success
    result = provider.stop()
    assert result.success and not result.confirmed
    assert result.detail == "previous_request_observed_intended_stopped" and action.call_count == 1
    provider.new_intent()
    assert not provider.check_credentials().success  # Old requests cannot authorize a new episode.


def test_failed_destroy_does_not_treat_404_as_confirmed_destruction(provider, respx_mock):
    provider.mode = "terminate"
    respx_mock.get(URL).respond(200, json={"instances": INSTANCE})
    assert provider.check_credentials().success
    action = respx_mock.delete(URL).mock(side_effect=httpx.ReadTimeout("synthetic"))
    assert provider.stop().retryable
    respx_mock.get(URL).respond(404, json={"success": False})
    assert not provider.check_credentials().success
    assert not provider.stop().success and action.call_count == 1


def test_body_budget_timeout_is_unknown_then_reconciled_without_duplicate_put(
    provider, respx_mock, monkeypatch
):
    elapsed = [0.0]
    monkeypatch.setattr(time, "monotonic", lambda: elapsed[0])

    class Trickle(httpx.SyncByteStream):
        def __iter__(self):
            for chunk in (b'{"success":', b"true", b"}"):
                elapsed[0] += 1
                yield chunk

    read = respx_mock.get(URL).respond(200, json={"instances": INSTANCE})
    assert provider.check_credentials().success
    action = respx_mock.put(URL).respond(200, stream=Trickle())
    result = provider.stop()
    assert not result.success and result.retryable
    assert result.detail == "response_body_timeout_delivery_unknown"
    read.respond(200, json={"instances": {**INSTANCE, "intended_status": "stopped"}})
    assert provider.check_credentials().success
    assert provider.stop().success and action.call_count == 1


@pytest.mark.parametrize(
    "code,retryable",
    [(400, False), (401, False), (404, False), (429, True), (500, True), (503, True)],
)
def test_http_failures_are_categorical(provider, respx_mock, code, retryable):
    respx_mock.get(URL).respond(200, json={"instances": INSTANCE})
    assert provider.check_credentials().success
    respx_mock.put(URL).respond(code, text="synthetic-secret-reflection")
    result = provider.stop()
    assert result.detail == f"http_status_{code}" and result.retryable == retryable


def test_no_account_key_fallback_and_custom_credential_reference(provider, monkeypatch, respx_mock):
    monkeypatch.delenv("CONTAINER_API_KEY")
    monkeypatch.setenv("VAST_API_KEY", "synthetic-account-key")
    assert provider.check_credentials().detail == "missing_api_key_environment"
    assert not respx_mock.calls
    provider.api_key_env = "CLOUD_AUTH"
    monkeypatch.setenv("CLOUD_AUTH", "synthetic-custom-key")
    route = respx_mock.get(URL).respond(200, json={"instances": INSTANCE})
    assert provider.check_credentials().success
    assert route.calls.last.request.headers["Authorization"] == "Bearer synthetic-custom-key"


def test_redirect_bad_json_oversized_body_and_private_debug(provider, respx_mock, caplog):
    read = respx_mock.get(URL).respond(302, headers={"Location": "https://invalid.example"})
    assert provider.check_credentials().detail == "http_status_302"
    assert len(respx_mock.calls) == 1
    read.respond(200, content=b"not json")
    assert provider.check_credentials().detail == "invalid_response"
    read.respond(200, content=b"x" * (1_048_576 + 1))
    assert provider.check_credentials().detail == "response_too_large"
    read.respond(200, json={"instances": {**INSTANCE, "jupyter_token": "synthetic-private-token"}})
    with caplog.at_level(logging.DEBUG):
        assert provider.check_credentials().success
    assert "synthetic-vast-key" not in caplog.text
    assert "synthetic-private-token" not in caplog.text
    assert "123456" not in caplog.text


def test_failed_recheck_consumes_previous_preflight(provider, respx_mock):
    read = respx_mock.get(URL).respond(200, json={"instances": INSTANCE})
    assert provider.check_credentials().success
    read.respond(403)
    assert not provider.check_credentials().success
    assert provider.stop().detail == "fresh_preflight_required"
    provider.mode = "unsupported"
    assert provider.check_credentials().detail == "invalid_action_mode"
