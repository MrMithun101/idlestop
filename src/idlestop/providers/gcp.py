"""Compute REST + optional google-auth, pinned to the metadata server's VM.

Official sources verified 2026-12-06:
https://docs.cloud.google.com/compute/docs/reference/rest/v1/instances/get
https://docs.cloud.google.com/compute/docs/reference/rest/v1/instances/stop
https://docs.cloud.google.com/compute/docs/reference/rest/v1/instances/delete
https://docs.cloud.google.com/compute/docs/reference/rest/v1/instances/testIamPermissions
https://google-auth.readthedocs.io/en/latest/reference/google.auth.html
https://google-auth.readthedocs.io/en/latest/reference/google.auth.transport.html
An Operation is acceptance, not proof of shutdown. Local SSD stop is blocked.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any, cast

from idlestop.network import ResponseBodyError, private_network, read_response_body
from idlestop.providers.base import CheckResult, ProviderError, StopResult, request_json


@dataclass(frozen=True)
class AuthResponse:
    status: int
    data: bytes
    headers: dict[str, str]


class AuthRequest:
    """google-auth transport over HTTPX; no ambient proxies or redirects."""

    def __call__(
        self,
        url: str,
        method: str = "GET",
        body: bytes | str | None = None,
        headers: dict[str, str] | None = None,
        timeout: float | None = None,
        **kwargs: Any,
    ) -> AuthResponse:
        import httpx

        with (
            private_network(),
            httpx.Client(
                timeout=min(timeout or 3, 3), trust_env=False, follow_redirects=False
            ) as client,
        ):
            with client.stream(method, url, content=body, headers=headers) as response:
                try:
                    data = read_response_body(response, 1_048_576)
                except ResponseBodyError as error:
                    raise ProviderError(
                        "auth_response_body_timeout"
                        if error.reason == "timeout"
                        else "auth_response_too_large",
                        error.reason == "timeout",
                    ) from None
                return AuthResponse(response.status_code, data, dict(response.headers))


class GcpProvider:
    name = "gcp"

    def __init__(
        self, identity: dict[str, str], mode: str = "stop", credentials: Any = None
    ) -> None:
        self.identity = dict(identity)
        self.mode = mode
        self.credentials = credentials
        self.checked = False
        self.attempted = False
        self.reconciled = False
        self.request_id = str(uuid.uuid4())
        self.operation: str | None = None

    def detect(self) -> bool:
        return bool(self.identity)

    def new_intent(self) -> None:
        self.request_id = str(uuid.uuid4())
        self.attempted = False
        self.checked = False
        self.reconciled = False

    def describe(self) -> str:
        return (
            f"GCP VM {self.identity['project']}/{self.identity['zone']}/{self.identity['instance']}"
        )

    @property
    def url(self) -> str:
        return (
            "https://compute.googleapis.com/compute/v1/projects/"
            + self.identity["project"]
            + "/zones/"
            + self.identity["zone"]
            + "/instances/"
            + self.identity["instance"]
        )

    def _headers(self) -> dict[str, str]:
        with private_network():
            if self.credentials is None:
                import google.auth

                self.credentials, _ = cast(Any, google.auth.default)(
                    scopes=["https://www.googleapis.com/auth/compute"], request=AuthRequest()
                )
            headers: dict[str, str] = {}
            self.credentials.before_request(AuthRequest(), "GET", self.url, headers)
            return headers

    def check_credentials(self) -> CheckResult:
        self.checked = False
        try:
            headers = self._headers()
            _, data = request_json("GET", self.url, headers)
            if (
                data.get("name") != self.identity["instance"]
                or str(data.get("id")) != self.identity["numeric_id"]
            ):
                raise ProviderError("target_identity_mismatch")
            self.reconciled = (
                self.attempted
                and self.mode == "stop"
                and data.get("status") in ("STOPPING", "TERMINATED")
            )
            if data.get("status") != "RUNNING" and not self.reconciled:
                raise ProviderError("local_instance_not_running")
            disks = data.get("disks")
            # Unknown disk evidence cannot establish that stop is safe for Local SSD.
            # Type defaults to PERSISTENT when omitted, per the official GET schema:
            # https://docs.cloud.google.com/compute/docs/reference/rest/v1/instances/get
            # Rechecked 2026-12-07. Explicit unknown types/malformed entries fail closed.
            if not isinstance(disks, list) or any(
                not isinstance(disk, dict)
                or disk.get("type", "PERSISTENT") not in ("SCRATCH", "PERSISTENT")
                for disk in disks
            ):
                raise ProviderError("invalid_disk_inventory")
            if self.mode == "stop" and any(disk.get("type") == "SCRATCH" for disk in disks):
                raise ProviderError("local_ssd_stop_requires_separate_data_policy")
            accelerators = data.get("guestAccelerators")
            if accelerators is not None and (
                not isinstance(accelerators, list)
                or not accelerators
                or any(
                    not isinstance(gpu, dict)
                    or type(gpu.get("acceleratorCount")) is not int
                    or gpu["acceleratorCount"] < 1
                    for gpu in accelerators
                )
            ):
                raise ProviderError("assigned_gpu_inventory_unknown")
            count = (
                None
                if accelerators is None
                else sum(gpu["acceleratorCount"] for gpu in accelerators)
            )
            permission = (
                "compute.instances.stop" if self.mode == "stop" else "compute.instances.delete"
            )
            _, allowed = request_json(
                "POST", self.url + "/testIamPermissions", headers, {"permissions": [permission]}
            )
            permissions = allowed.get("permissions", [])
            if not isinstance(permissions, list) or permission not in permissions:
                raise ProviderError("missing_action_permission")
            warnings = [
                "Disks/static IPs can remain billable; "
                "accepted Operation is not confirmed shutdown."
            ]
            scheduling = data.get("scheduling")
            if isinstance(scheduling, dict) and (
                scheduling.get("preemptible") or scheduling.get("provisioningModel") == "SPOT"
            ):
                warnings.append(
                    "Spot/preemptible VM: interruption and restart availability can differ."
                )
            self.checked = True
            return CheckResult(True, "identity_and_iam_permission_verified", count, tuple(warnings))
        except ImportError:
            return CheckResult(False, "install_idlestop_gcp_extra")
        except ProviderError as error:
            return CheckResult(False, error.detail)
        except Exception:
            return CheckResult(False, "authentication_or_response_error")

    def stop(self, dry: bool = False) -> StopResult:
        if dry:
            check = self.check_credentials()
            return StopResult(
                check.success, "noop_iam_read_check" if check.success else check.detail
            )
        if not self.checked:
            return StopResult(False, "fresh_preflight_required")
        self.checked = False
        if self.reconciled:
            return StopResult(True, "previous_request_state_reconciled")
        try:
            self.attempted = True
            suffix = "/stop" if self.mode == "stop" else ""
            _, operation = request_json(
                "POST" if self.mode == "stop" else "DELETE",
                self.url + suffix + "?requestId=" + self.request_id,
                self._headers(),
            )
            if operation.get("error"):
                return StopResult(False, "operation_reported_error")
            if (
                not operation.get("name")
                or operation.get("status") not in ("PENDING", "RUNNING", "DONE")
                or str(operation.get("targetId")) != self.identity["numeric_id"]
            ):
                return StopResult(False, "invalid_operation_acknowledgement", True)
            return StopResult(True, "operation_accepted")
        except ProviderError as error:
            return StopResult(False, error.detail, error.retryable)
        except Exception:
            return StopResult(False, "authentication_or_response_error")
