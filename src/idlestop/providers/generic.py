"""User-owned shell command; noop never executes the command."""

from __future__ import annotations

import threading
import time

from idlestop.hooks import Command
from idlestop.providers.base import CheckResult, StopResult


class GenericProvider:
    name = "generic"

    def __init__(self, command: str | None, mode: str = "stop") -> None:
        self.command = command
        self.mode = mode
        self.checked = False
        self.cancelled = threading.Event()

    def detect(self) -> bool:
        return bool(self.command)

    def describe(self) -> str:
        return "Generic local user-configured stop command (contents omitted)"

    def check_credentials(self) -> CheckResult:
        self.cancelled.clear()
        self.checked = bool(self.command and self.command.strip())
        return CheckResult(
            self.checked,
            "command_configured_permissions_unproven"
            if self.checked
            else "selected_action_command_missing",
            warnings=(
                "User code can delete data; exit success does not prove shutdown. "
                "No automatic command retries.",
            ),
        )

    def stop(self, dry: bool = False) -> StopResult:
        if dry:
            check = self.check_credentials()
            return StopResult(
                check.success, "noop_command_not_executed" if check.success else check.detail
            )
        if not self.checked or not self.command or self.cancelled.is_set():
            return StopResult(False, "fresh_preflight_required")
        self.checked = False
        task = Command(self.command, time.monotonic(), 30)
        try:
            while True:
                if self.cancelled.is_set():
                    task.cancel(time.monotonic())
                result = task.poll(time.monotonic())
                if result is not None:
                    return StopResult(
                        result.success,
                        "command_accepted_shutdown_unconfirmed"
                        if result.success
                        else result.detail,
                    )
                time.sleep(0.05)
        finally:
            task.close()

    def cancel(self) -> None:
        self.cancelled.set()
