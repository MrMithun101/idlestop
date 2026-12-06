"""EC2 stop/terminate, constrained to IMDSv2's local instance identity.

Verified 2026-12-06:
https://docs.aws.amazon.com/boto3/latest/reference/services/ec2/client/stop_instances.html
https://docs.aws.amazon.com/boto3/latest/reference/services/ec2/client/terminate_instances.html
https://docs.aws.amazon.com/boto3/latest/reference/services/ec2/client/describe_instances.html
https://docs.aws.amazon.com/boto3/latest/reference/services/ec2/client/describe_instance_types.html
https://docs.aws.amazon.com/sdkref/latest/guide/feature-imds-credentials.html
https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/using-spot-instances-request.html
"""

from __future__ import annotations

from typing import Any

from idlestop.network import private_network
from idlestop.providers.base import CheckResult, ProviderError, StopResult


class AwsProvider:
    name = "aws"

    def __init__(self, identity: dict[str, str], mode: str = "stop", client: Any = None) -> None:
        self.identity = dict(identity)
        self.mode = mode
        self.client = client
        self.checked = False
        self.attempted = False
        self.reconciled = False

    def detect(self) -> bool:
        return bool(self.identity)

    def describe(self) -> str:
        return f"AWS EC2 {self.identity['instance_id']} in {self.identity['region']}"

    def _client(self) -> Any:
        if self.client is None:
            import boto3  # type: ignore[import-untyped]
            import botocore.session  # type: ignore[import-untyped]
            from botocore.config import Config  # type: ignore[import-untyped]

            session = botocore.session.get_session()
            session.set_config_variable("ec2_metadata_v1_disabled", True)
            self.client = boto3.Session(botocore_session=session).client(
                "ec2",
                region_name=self.identity["region"],
                config=Config(
                    connect_timeout=2, read_timeout=2, retries={"total_max_attempts": 1}, proxies={}
                ),
            )
        return self.client

    @staticmethod
    def _error(error: Exception) -> tuple[str, bool]:
        # SDK error text/metadata may contain signed requests or user content.
        response = getattr(error, "response", {})
        code = response.get("Error", {}).get("Code", "") if isinstance(response, dict) else ""
        if code in {
            "DryRunOperation",
            "UnauthorizedOperation",
            "AccessDenied",
            "AuthFailure",
            "InvalidInstanceID.NotFound",
        }:
            return str(code), False
        if code in {"RequestLimitExceeded", "Throttling", "InternalError", "ServiceUnavailable"}:
            return str(code), True
        return "sdk_error_delivery_unknown", True

    def check_credentials(self) -> CheckResult:
        self.checked = False
        try:
            with private_network():
                client = self._client()
                result = client.describe_instances(InstanceIds=[self.identity["instance_id"]])
                instances = [
                    item for group in result["Reservations"] for item in group["Instances"]
                ]
                if (
                    len(instances) != 1
                    or instances[0]["InstanceId"] != self.identity["instance_id"]
                ):
                    raise ProviderError("target_identity_mismatch")
                instance = instances[0]
                if instance["InstanceType"] != self.identity["instance_type"]:
                    raise ProviderError("instance_type_changed")
                state = instance["State"]["Name"]
                self.reconciled = self.attempted and state in (
                    ("stopping", "stopped")
                    if self.mode == "stop"
                    else ("shutting-down", "terminated")
                )
                if state != "running" and not self.reconciled:
                    raise ProviderError("local_instance_not_running")
                warnings = [
                    "EBS/storage/IP charges can remain; instance-store data is lost on stop."
                ]
                if self.mode == "stop" and instance.get("RootDeviceType") != "ebs":
                    raise ProviderError("only_ebs_backed_stop_supported")
                if instance.get("InstanceLifecycle") == "spot":
                    warnings.append(
                        "Spot instance: interruption/restart/availability differ from on-demand."
                    )
                    if self.mode == "stop" and not self.reconciled:
                        spot_id = instance.get("SpotInstanceRequestId")
                        spots = client.describe_spot_instance_requests(
                            SpotInstanceRequestIds=[spot_id]
                        )["SpotInstanceRequests"]
                        if (
                            len(spots) != 1
                            or spots[0].get("Type") != "persistent"
                            or spots[0].get("LaunchGroup")
                        ):
                            raise ProviderError("spot_request_not_stoppable")
                count: int | None = None
                try:
                    types = client.describe_instance_types(
                        InstanceTypes=[self.identity["instance_type"]]
                    )["InstanceTypes"]
                except Exception:
                    warnings.append(
                        "Assigned GPU count unavailable; full-machine UUID declaration required."
                    )
                else:
                    if (
                        len(types) != 1
                        or types[0]["InstanceType"] != self.identity["instance_type"]
                    ):
                        raise ProviderError("assigned_gpu_inventory_unknown")
                    gpus = types[0].get("GpuInfo", {}).get("Gpus", [])
                    if not gpus or any(
                        type(gpu.get("Count")) is not int or gpu["Count"] < 1 for gpu in gpus
                    ):
                        raise ProviderError("assigned_gpu_inventory_unknown")
                    count = sum(gpu["Count"] for gpu in gpus)
                if not self.reconciled:
                    method = (
                        client.stop_instances if self.mode == "stop" else client.terminate_instances
                    )
                    try:
                        method(InstanceIds=[self.identity["instance_id"]], DryRun=True)
                    except Exception as error:
                        code, _ = self._error(error)
                        if code != "DryRunOperation":
                            raise ProviderError(code) from None
                    else:
                        raise ProviderError("missing_dry_run_permission_acknowledgement")
                self.checked = True
                return CheckResult(
                    True,
                    "identity_and_dry_run_permission_verified",
                    count,
                    tuple(warnings),
                )
        except ImportError:
            return CheckResult(False, "install_idlestop_aws_extra")
        except ProviderError as error:
            return CheckResult(False, error.detail)
        except Exception as error:
            return CheckResult(False, self._error(error)[0])

    def stop(self, dry: bool = False) -> StopResult:
        if dry:
            check = self.check_credentials()
            return StopResult(check.success, "noop_aws_dry_run" if check.success else check.detail)
        if not self.checked:
            return StopResult(False, "fresh_preflight_required")
        self.checked = False
        if self.reconciled:
            return StopResult(True, "previous_request_state_reconciled")
        try:
            with private_network():
                client = self._client()
                method = (
                    client.stop_instances if self.mode == "stop" else client.terminate_instances
                )
                self.attempted = True
                data = method(InstanceIds=[self.identity["instance_id"]], DryRun=False)
                key = "StoppingInstances" if self.mode == "stop" else "TerminatingInstances"
                items = data[key]
                allowed = (
                    ("stopping", "stopped")
                    if self.mode == "stop"
                    else ("shutting-down", "terminated")
                )
                if (
                    len(items) != 1
                    or items[0]["InstanceId"] != self.identity["instance_id"]
                    or items[0]["CurrentState"]["Name"] not in allowed
                ):
                    return StopResult(False, "invalid_action_acknowledgement", True)
                return StopResult(True, "request_accepted")
        except Exception as error:
            detail, retryable = self._error(error)
            return StopResult(False, detail, retryable)
