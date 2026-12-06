"""RunPod REST v2, using only the locally assigned RUNPOD_POD_ID.

Official sources verified 2026-12-06:
https://docs.runpod.io/api-reference-v2/overview
https://api.runpod.io/v2/openapi.json (authoritative endpoint/response schemas)
https://docs.runpod.io/pods/templates/environment-variables
https://docs.runpod.io/pods/manage-pods
https://docs.runpod.io/pods/storage/types
REST v1 is unavailable. Stop preserves billable storage; terminate deletes the pod.
"""

from __future__ import annotations

import os

from idlestop.providers.base import (
    CheckResult,
    ProviderError,
    StopResult,
    identifier,
    request_json,
)


class RunpodProvider:
    name = "runpod"

    def __init__(self, api_key_env: str = "RUNPOD_API_KEY", mode: str = "stop") -> None:
        self.pod_id = os.environ.get("RUNPOD_POD_ID", "")
        self.api_key_env = api_key_env
        self.mode = mode
        self.checked = False
        self.attempted = False
        self.exited = False
        self.count: int | None = None

    def detect(self) -> bool:
        return bool(self.pod_id)

    def new_intent(self) -> None:
        self.attempted = False
        self.checked = False
        self.exited = False

    def describe(self) -> str:
        try:
            return f"RunPod pod {identifier(self.pod_id)}"
        except ProviderError:
            return "RunPod local identity missing or invalid"

    def _request(
        self, method: str, suffix: str = "", action: bool = False
    ) -> tuple[int, dict[str, object]]:
        key = os.environ.get(self.api_key_env)
        if not key:
            raise ProviderError("missing_api_key_environment")
        target = identifier(self.pod_id)
        return request_json(
            method,
            f"https://api.runpod.io/v2/pods/{target}{suffix}",
            {"Authorization": f"Bearer {key}"},
            {"action": "stop"} if action else None,
        )

    def check_credentials(self) -> CheckResult:
        self.checked = False
        try:
            _, data = self._request("GET")
            if data.get("id") != self.pod_id:
                raise ProviderError("target_identity_mismatch")
            gpu = data.get("gpu")
            if not isinstance(gpu, dict):
                raise ProviderError("assigned_gpu_inventory_unknown")
            count = gpu.get("count")
            if count is not None and (type(count) is not int or count < 1):
                raise ProviderError("assigned_gpu_inventory_unknown")
            status = data.get("status")
            self.exited = status == "EXITED" and self.attempted and self.mode == "stop"
            actions = data.get("actions")
            if data.get("locked") is True:
                raise ProviderError("pod_locked")
            if not self.exited and (
                status != "RUNNING" or not isinstance(actions, list) or self.mode not in actions
            ):
                raise ProviderError("action_not_available_for_local_pod")
            self.count = count
            self.checked = True
            return CheckResult(
                True,
                "read_access_verified_action_permission_unproven",
                count,
                (
                    "Stop clears container disk; volume/network storage can remain billable. "
                    "API read access does not prove stop permission.",
                ),
            )
        except ProviderError as error:
            return CheckResult(False, error.detail)

    def stop(self, dry: bool = False) -> StopResult:
        if dry:
            check = self.check_credentials()
            return StopResult(
                check.success, "noop_read_check_only" if check.success else check.detail
            )
        if not self.checked:
            return StopResult(False, "fresh_preflight_required")
        self.checked = False
        if self.exited:
            return StopResult(True, "previous_request_observed_exited", confirmed=True)
        try:
            self.attempted = True
            if self.mode == "terminate":
                code, _ = self._request("DELETE")
                if code != 204:
                    raise ProviderError("invalid_terminate_acknowledgement")
            else:
                code, data = self._request("POST", "/action", action=True)
                if (
                    code != 200
                    or data.get("id") != self.pod_id
                    or data.get("status") not in ("RUNNING", "EXITED", "STOPPING")
                ):
                    raise ProviderError("invalid_stop_acknowledgement", True)
            return StopResult(True, "request_accepted")
        except ProviderError as error:
            return StopResult(False, error.detail, error.retryable)
