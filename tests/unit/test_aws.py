import socket

import boto3
import pytest
from botocore.stub import Stubber

from idlestop.providers.aws import AwsProvider

IDENTITY = {
    "instance_id": "i-0123456789abcdef0",
    "region": "us-east-1",
    "instance_type": "g4dn.xlarge",
}


def test_native_sdk_factory_uses_configured_region_and_no_automatic_retries(monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "synthetic-access")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "synthetic-secret")
    monkeypatch.setenv("AWS_CONFIG_FILE", "/dev/null")
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", "/dev/null")
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    monkeypatch.delenv("AWS_DEFAULT_PROFILE", raising=False)
    monkeypatch.setattr(
        socket.socket,
        "connect",
        lambda *args: (_ for _ in ()).throw(AssertionError("network forbidden")),
    )
    provider = AwsProvider(IDENTITY)
    client = provider._client()
    assert client.meta.region_name == IDENTITY["region"]
    assert client.meta.config.retries["total_max_attempts"] == 1
    assert client.meta.config.proxies == {}
    assert provider._client() is client


INSTANCE = {
    "InstanceId": IDENTITY["instance_id"],
    "InstanceType": IDENTITY["instance_type"],
    "State": {"Name": "running"},
    "RootDeviceType": "ebs",
}


@pytest.fixture
def sdk():
    # Synthetic credentials supplied directly; no credential/metadata network.
    client = boto3.client(
        "ec2",
        region_name="us-east-1",
        aws_access_key_id="synthetic-access",
        aws_secret_access_key="synthetic-secret",
    )
    with Stubber(client) as stub:
        yield AwsProvider(IDENTITY, client=client), stub
        stub.assert_no_pending_responses()


def checks(stub, instance=None, terminate=False, permission="DryRunOperation"):
    instance = INSTANCE if instance is None else instance
    stub.add_response(
        "describe_instances",
        {"Reservations": [{"Instances": [instance]}]},
        {"InstanceIds": [IDENTITY["instance_id"]]},
    )
    stub.add_response(
        "describe_instance_types",
        {
            "InstanceTypes": [
                {"InstanceType": IDENTITY["instance_type"], "GpuInfo": {"Gpus": [{"Count": 1}]}}
            ]
        },
        {"InstanceTypes": [IDENTITY["instance_type"]]},
    )
    stub.add_client_error(
        "terminate_instances" if terminate else "stop_instances",
        permission,
        "synthetic error must not be logged",
        expected_params={"InstanceIds": [IDENTITY["instance_id"]], "DryRun": True},
    )


def test_stop_noop_permission_and_real_request(sdk):
    provider, stub = sdk
    assert provider.detect() and IDENTITY["instance_id"] in provider.describe()
    checks(stub)
    assert provider.stop(dry=True).success
    checks(stub)
    assert provider.check_credentials().gpu_count == 1
    stub.add_response(
        "stop_instances",
        {
            "StoppingInstances": [
                {"InstanceId": IDENTITY["instance_id"], "CurrentState": {"Name": "stopping"}}
            ]
        },
        {"InstanceIds": [IDENTITY["instance_id"]], "DryRun": False},
    )
    assert provider.stop().success
    assert not provider.stop().success


def test_terminate_is_separate_operation_and_dryrun(sdk):
    provider, stub = sdk
    provider.mode = "terminate"
    checks(stub, terminate=True)
    assert provider.check_credentials().success
    stub.add_response(
        "terminate_instances",
        {
            "TerminatingInstances": [
                {"InstanceId": IDENTITY["instance_id"], "CurrentState": {"Name": "shutting-down"}}
            ]
        },
        {"InstanceIds": [IDENTITY["instance_id"]], "DryRun": False},
    )
    assert provider.stop().success


def test_permission_failure_blocks_mutation(sdk):
    provider, stub = sdk
    checks(stub, permission="UnauthorizedOperation")
    assert provider.check_credentials().detail == "UnauthorizedOperation"
    assert not provider.stop().success


@pytest.mark.parametrize(
    "changes,detail",
    [
        ({"InstanceId": "i-00000000000000000"}, "target_identity_mismatch"),
        ({"InstanceType": "g5.xlarge"}, "instance_type_changed"),
        ({"State": {"Name": "stopped"}}, "local_instance_not_running"),
        ({"RootDeviceType": "instance-store"}, "only_ebs_backed_stop_supported"),
    ],
)
def test_local_identity_and_stop_capability_checks(sdk, changes, detail):
    provider, stub = sdk
    stub.add_response(
        "describe_instances",
        {"Reservations": [{"Instances": [{**INSTANCE, **changes}]}]},
        {"InstanceIds": [IDENTITY["instance_id"]]},
    )
    assert provider.check_credentials().detail == detail


def test_reconcile_after_transient_failure_and_no_duplicate_stop(sdk):
    provider, stub = sdk
    checks(stub)
    assert provider.check_credentials().success
    stub.add_client_error(
        "stop_instances",
        "InternalError",
        expected_params={"InstanceIds": [IDENTITY["instance_id"]], "DryRun": False},
    )
    assert provider.stop().retryable
    stub.add_response(
        "describe_instances",
        {"Reservations": [{"Instances": [{**INSTANCE, "State": {"Name": "stopping"}}]}]},
        {"InstanceIds": [IDENTITY["instance_id"]]},
    )
    stub.add_response(
        "describe_instance_types",
        {
            "InstanceTypes": [
                {"InstanceType": IDENTITY["instance_type"], "GpuInfo": {"Gpus": [{"Count": 1}]}}
            ]
        },
        {"InstanceTypes": [IDENTITY["instance_type"]]},
    )
    assert provider.check_credentials().success
    assert provider.stop().detail == "previous_request_state_reconciled"


def test_nonpersistent_spot_is_blocked(sdk):
    provider, stub = sdk
    stub.add_response(
        "describe_instances",
        {
            "Reservations": [
                {
                    "Instances": [
                        {
                            **INSTANCE,
                            "InstanceLifecycle": "spot",
                            "SpotInstanceRequestId": "sir-synthetic",
                        }
                    ]
                }
            ]
        },
        {"InstanceIds": [IDENTITY["instance_id"]]},
    )
    stub.add_response(
        "describe_spot_instance_requests",
        {"SpotInstanceRequests": [{"Type": "one-time"}]},
        {"SpotInstanceRequestIds": ["sir-synthetic"]},
    )
    assert provider.check_credentials().detail == "spot_request_not_stoppable"


def test_inventory_permission_failure_requires_declared_uuid_gate(sdk):
    provider, stub = sdk
    stub.add_response(
        "describe_instances",
        {"Reservations": [{"Instances": [INSTANCE]}]},
        {"InstanceIds": [IDENTITY["instance_id"]]},
    )
    stub.add_client_error(
        "describe_instance_types",
        "UnauthorizedOperation",
        expected_params={"InstanceTypes": [IDENTITY["instance_type"]]},
    )
    stub.add_client_error(
        "stop_instances",
        "DryRunOperation",
        expected_params={"InstanceIds": [IDENTITY["instance_id"]], "DryRun": True},
    )
    result = provider.check_credentials()
    assert result.success and result.gpu_count is None
    assert any("declaration required" in warning for warning in result.warnings)
