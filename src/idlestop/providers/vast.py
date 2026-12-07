"""Vast.ai single-instance REST adapter, pinned to local CONTAINER_ID.

Official contracts checked 2026-12-07:
https://docs.vast.ai/api-reference/instances/show-instance
https://docs.vast.ai/api-reference/instances/manage-instance
https://docs.vast.ai/api-reference/instances/destroy-instance
https://docs.vast.ai/guides/instances/docker-environment
The trailing slash follows vast-ai/vast-cli at fbbe4c2b6058dc0908a0681bc593b62ae609133c.
Stop preserves instance data but storage remains billable; destroy deletes data.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping

from idlestop.providers.base import CheckResult, ProviderError, StopResult, request_json


def valid_instance_id(value: str) -> bool:
    return re.fullmatch(r"[1-9][0-9]{0,19}", value) is not None


def locally_detected(environ: Mapping[str, str]) -> bool:
    return valid_instance_id(environ.get("CONTAINER_ID", "")) and bool(
        environ.get("VAST_CONTAINERLABEL", "").strip()
    )


class VastProvider:
    name = "vast"

    def __init__(self, api_key_env: str = "CONTAINER_API_KEY", mode: str = "stop") -> None:
        self.instance_id = os.environ.get("CONTAINER_ID", "")
        self.local_markers = locally_detected(os.environ)
        self.api_key_env = api_key_env
        self.mode = mode
        self.checked = False
        self.attempted = False
        self.stop_requested = False

    def detect(self) -> bool:
        return self.local_markers

    def describe(self) -> str:
        if valid_instance_id(self.instance_id):
            return f"Vast.ai instance {self.instance_id}"
        return "Vast.ai local identity missing or invalid"

    def new_intent(self) -> None:
        self.checked = False
        self.attempted = False
        self.stop_requested = False

    def _request(self, method: str) -> tuple[int, dict[str, object]]:
        if not valid_instance_id(self.instance_id):
            raise ProviderError("invalid_local_identity")
        key = os.environ.get(self.api_key_env)
        if not key:
            raise ProviderError("missing_api_key_environment")
        return request_json(
            method,
            f"https://console.vast.ai/api/v0/instances/{self.instance_id}/",
            {"Authorization": f"Bearer {key}"},
            {"state": "stopped"} if method == "PUT" else None,
        )

    def check_credentials(self) -> CheckResult:
        self.checked = False
        self.stop_requested = False
        try:
            if self.mode not in ("stop", "terminate"):
                raise ProviderError("invalid_action_mode")
            code, data = self._request("GET")
            row = data.get("instances")
            if (
                code != 200
                or not isinstance(row, dict)
                or ("success" in data and data["success"] is not True)
            ):
                raise ProviderError("invalid_instance_response")
            if type(row.get("id")) is not int or row["id"] != int(self.instance_id):
                raise ProviderError("target_identity_mismatch")
            count = row.get("num_gpus")
            if count is not None and (type(count) is not int or count < 1):
                raise ProviderError("assigned_gpu_inventory_unknown")
            # Desired state is evidence of an accepted request, never proof of shutdown.
            # Only reconcile a stop following our own attempt in this idle episode.
            self.stop_requested = (
                self.attempted and self.mode == "stop" and row.get("intended_status") == "stopped"
            )
            if not self.stop_requested and any(
                row.get(field) != "running"
                for field in ("actual_status", "intended_status", "cur_state", "next_state")
            ):
                raise ProviderError("action_not_available_for_local_instance")
            self.checked = True
            return CheckResult(
                True,
                "read_access_verified_action_permission_unproven",
                count,
                (
                    "Vast stop preserves instance data but storage stays billable; "
                    "restart needs available GPUs. Terminate destroys instance data. "
                    "Read access does not prove action permission.",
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
        if self.stop_requested:
            return StopResult(True, "previous_request_observed_intended_stopped")
        try:
            self.attempted = True
            code, data = self._request("DELETE" if self.mode == "terminate" else "PUT")
            if code != 200 or data.get("success") is not True:
                raise ProviderError("invalid_action_acknowledgement", True)
            return StopResult(True, "request_accepted")
        except ProviderError as error:
            return StopResult(False, error.detail, error.retryable)
