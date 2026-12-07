import json

import httpx
import pytest

from idlestop.providers.gcp import AuthRequest, GcpProvider

IDENTITY = {
    "project": "synthetic-project",
    "zone": "us-central1-a",
    "instance": "synthetic-vm",
    "numeric_id": "123456",
}
VM = {
    "name": "synthetic-vm",
    "id": "123456",
    "status": "RUNNING",
    "guestAccelerators": [{"acceleratorCount": 1}],
    "disks": [],
}


class Credentials:
    def before_request(self, request, method, url, headers):
        headers["Authorization"] = "Bearer synthetic-gcp-token"


@pytest.fixture
def provider():
    return GcpProvider(IDENTITY, credentials=Credentials())


def checks(provider, respx_mock, vm=VM, permissions=None):
    respx_mock.get(provider.url).respond(200, json=vm)
    respx_mock.post(provider.url + "/testIamPermissions").respond(
        200,
        json={"permissions": ["compute.instances.stop"] if permissions is None else permissions},
    )


def test_iam_noop_and_stop_operation(provider, respx_mock):
    checks(provider, respx_mock)
    assert provider.detect() and "synthetic-vm" in provider.describe()
    assert provider.stop(dry=True).success
    assert not any("/stop" in str(call.request.url) for call in respx_mock.calls)
    assert provider.check_credentials().gpu_count == 1
    route = respx_mock.post(
        provider.url + "/stop", params={"requestId": provider.request_id}
    ).respond(200, json={"name": "synthetic-operation", "targetId": "123456", "status": "PENDING"})
    assert provider.stop().success and route.call_count == 1
    assert not provider.stop().success


@pytest.mark.parametrize(
    "changes,detail",
    [
        ({"id": "654321"}, "target_identity_mismatch"),
        ({"status": "TERMINATED"}, "local_instance_not_running"),
        ({"disks": [{"type": "SCRATCH"}]}, "local_ssd_stop_requires_separate_data_policy"),
        ({"guestAccelerators": []}, "assigned_gpu_inventory_unknown"),
    ],
)
def test_bad_identity_storage_or_inventory_blocks_mutation(provider, respx_mock, changes, detail):
    checks(provider, respx_mock, {**VM, **changes})
    assert provider.check_credentials().detail == detail
    assert not provider.stop().success


def test_permission_failure_and_spot_warning(provider, respx_mock):
    checks(provider, respx_mock, permissions=[])
    assert provider.check_credentials().detail == "missing_action_permission"
    checks(provider, respx_mock, {**VM, "scheduling": {"provisioningModel": "SPOT"}})
    assert any("Spot" in text for text in provider.check_credentials().warnings)


@pytest.mark.parametrize("disks", [None, [None], ["SCRATCH"], [{"type": "UNKNOWN"}]])
def test_unknown_disk_evidence_cannot_bypass_local_ssd_guard(provider, respx_mock, disks):
    vm = {**VM, "disks": disks}
    if disks is None:
        vm.pop("disks")
    checks(provider, respx_mock, vm)
    assert not provider.check_credentials().success
    assert not provider.stop().success
    assert all("/stop" not in str(call.request.url) for call in respx_mock.calls)


def test_documented_default_persistent_disk_type_remains_supported(provider, respx_mock):
    checks(provider, respx_mock, {**VM, "disks": [{"source": "synthetic-persistent-disk"}]})
    assert provider.check_credentials().success


def test_missing_accelerator_count_needs_explicit_inventory_gate(provider, respx_mock):
    checks(
        provider,
        respx_mock,
        {key: value for key, value in VM.items() if key != "guestAccelerators"},
    )
    result = provider.check_credentials()
    assert result.success and result.gpu_count is None


def test_terminate_and_operation_error(provider, respx_mock):
    provider.mode = "terminate"
    checks(provider, respx_mock, permissions=["compute.instances.delete"])
    assert provider.check_credentials().success
    route = respx_mock.delete(provider.url, params={"requestId": provider.request_id}).respond(
        200,
        json={
            "name": "synthetic-operation",
            "targetId": "123456",
            "status": "DONE",
            "error": {"errors": [{"message": "synthetic secret"}]},
        },
    )
    assert provider.stop().detail == "operation_reported_error" and route.call_count == 1


def test_request_id_stays_stable_and_reconciles_timeout(provider, respx_mock):
    checks(provider, respx_mock)
    provider.check_credentials()
    route = respx_mock.post(provider.url + "/stop", params={"requestId": provider.request_id}).mock(
        side_effect=httpx.ReadTimeout("synthetic secret")
    )
    assert provider.stop().retryable
    checks(provider, respx_mock, {**VM, "status": "STOPPING"})
    assert provider.check_credentials().success
    assert provider.stop().success and route.call_count == 1
    old_id = provider.request_id
    provider.new_intent()
    assert provider.request_id != old_id and not provider.attempted


def test_google_auth_uses_httpx_transport_and_refreshes(provider, respx_mock, monkeypatch):
    token_url = "https://oauth2.googleapis.com/token"
    route = respx_mock.post(token_url).respond(200, json={"access_token": "synthetic-gcp-token"})

    class RefreshCredentials:
        def before_request(self, request, method, url, headers):
            result = request(token_url, method="POST", body=b"synthetic-body")
            assert result.status == 200
            headers["Authorization"] = "Bearer " + json.loads(result.data)["access_token"]

    monkeypatch.setattr("google.auth.default", lambda **kwargs: (RefreshCredentials(), None))
    provider.credentials = None
    checks(provider, respx_mock)
    assert provider.check_credentials().success and route.call_count == 1
    assert AuthRequest()(token_url, method="POST").status == 200
