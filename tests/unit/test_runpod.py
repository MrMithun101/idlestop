import logging

import httpx
import pytest

from idlestop.providers.runpod import RunpodProvider

URL = "https://api.runpod.io/v2/pods/synthetic-pod"
POD = {
    "id": "synthetic-pod",
    "status": "RUNNING",
    "gpu": {"count": 2},
    "actions": ["stop", "terminate"],
    "locked": False,
}


@pytest.fixture
def provider(monkeypatch):
    # Synthetic target/key only. respx prevents any real HTTP call.
    monkeypatch.setenv("RUNPOD_POD_ID", "synthetic-pod")
    monkeypatch.setenv("RUNPOD_API_KEY", "synthetic-runpod-key")
    return RunpodProvider()


def test_runpod_v2_stop_and_read_only_noop(provider, respx_mock):
    route = respx_mock.get(URL).respond(200, json=POD)
    assert provider.detect() and provider.describe() == "RunPod pod synthetic-pod"
    assert provider.stop(dry=True).success
    assert len(respx_mock.calls) == 1  # No POST masquerading as a dry-run flag.
    assert provider.check_credentials().gpu_count == 2
    action = respx_mock.post(URL + "/action", json={"action": "stop"}).respond(200, json=POD)
    assert provider.stop().success
    assert action.call_count == 1
    assert route.calls.last.request.headers["Authorization"] == "Bearer synthetic-runpod-key"
    assert not provider.stop().success  # A consumed preflight cannot authorize another send.


def test_terminate_uses_delete_and_requires_checked_target(provider, respx_mock):
    provider.mode = "terminate"
    assert not provider.stop().success
    respx_mock.get(URL).respond(200, json=POD)
    assert provider.check_credentials().success
    route = respx_mock.delete(URL).respond(204)
    assert provider.stop().success and route.call_count == 1


@pytest.mark.parametrize(
    "change,detail",
    [
        ({"id": "another-pod"}, "target_identity_mismatch"),
        ({"gpu": {"count": 0}}, "assigned_gpu_inventory_unknown"),
        ({"gpu": {"count": True}}, "assigned_gpu_inventory_unknown"),
        ({"locked": True}, "pod_locked"),
        ({"status": "EXITED"}, "action_not_available_for_local_pod"),
        ({"actions": []}, "action_not_available_for_local_pod"),
    ],
)
def test_bad_target_inventory_or_state_blocks_action(provider, respx_mock, change, detail):
    respx_mock.get(URL).respond(200, json={**POD, **change})
    assert provider.check_credentials().detail == detail
    assert not provider.stop().success
    assert all(call.request.method == "GET" for call in respx_mock.calls)


def test_ambiguous_send_reconciles_before_another_stop(provider, respx_mock):
    respx_mock.get(URL).respond(200, json=POD)
    assert provider.check_credentials().success
    route = respx_mock.post(URL + "/action").mock(side_effect=httpx.ReadTimeout("synthetic secret"))
    result = provider.stop()
    assert not result.success and result.retryable
    respx_mock.get(URL).respond(
        200, json={**POD, "status": "EXITED", "actions": ["start", "terminate"]}
    )
    assert provider.check_credentials().success
    assert provider.stop().confirmed
    assert route.call_count == 1


def test_missing_count_is_not_invented_and_requires_external_inventory_gate(provider, respx_mock):
    respx_mock.get(URL).respond(200, json={**POD, "gpu": {"id": "synthetic-gpu"}})
    check = provider.check_credentials()
    assert check.success and check.gpu_count is None


@pytest.mark.parametrize("status,retryable", [(401, False), (403, False), (429, True), (503, True)])
def test_http_errors_are_categorical(provider, respx_mock, status, retryable):
    respx_mock.get(URL).respond(200, json=POD)
    provider.check_credentials()
    respx_mock.post(URL + "/action").respond(status, text="synthetic secret reflection")
    result = provider.stop()
    assert result.detail == f"http_status_{status}" and result.retryable == retryable


def test_missing_key_bad_id_redirect_bad_json_and_secret_logging(
    provider, respx_mock, monkeypatch, caplog
):
    monkeypatch.delenv("RUNPOD_API_KEY")
    assert provider.check_credentials().detail == "missing_api_key_environment"
    monkeypatch.setenv("RUNPOD_API_KEY", "synthetic-runpod-key")
    provider.pod_id = "https://invalid.example"
    assert provider.check_credentials().detail == "invalid_local_identity"
    provider.pod_id = "synthetic-pod"
    respx_mock.get(URL).respond(302, headers={"location": "https://invalid.example"})
    assert provider.check_credentials().detail == "http_status_302"
    respx_mock.get(URL).respond(200, content=b"not json")
    assert provider.check_credentials().detail == "invalid_response"
    respx_mock.get(URL).respond(200, json=POD)
    with caplog.at_level(logging.DEBUG):
        assert provider.check_credentials().success
    assert "synthetic-runpod-key" not in caplog.text
    assert "synthetic-pod" not in caplog.text
