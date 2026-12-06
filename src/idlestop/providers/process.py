"""Transient cloud SDK/auth process. A second input message authorizes the real request.

The monitor obtains the read-only check first, samples telemetry/controls again,
then sends the action message. Credentials are inherited, never sent in argv/JSON.
"""

from __future__ import annotations

import json
import os
import select
import signal
import subprocess
import sys
import time
import uuid
from collections.abc import Callable
from dataclasses import asdict
from typing import Any

from idlestop.providers.base import CheckResult, ProviderError, StopResult


class ProcessProvider:
    name: str
    module: str

    def __init__(self, identity: dict[str, str], mode: str = "stop") -> None:
        self.identity = dict(identity)
        self.mode = mode
        self.process: subprocess.Popen[bytes] | None = None
        self.checked = False
        self.attempted = False
        self.request_id = str(uuid.uuid4())

    def detect(self) -> bool:
        return bool(self.identity)

    def new_intent(self) -> None:
        self.close()
        self.attempted = False
        self.request_id = str(uuid.uuid4())

    def describe(self) -> str:
        raise NotImplementedError

    def _send(self, payload: dict[str, object]) -> None:
        assert self.process is not None and self.process.stdin is not None
        self.process.stdin.write((json.dumps(payload) + "\n").encode())
        self.process.stdin.flush()

    def _receive(self) -> dict[str, Any]:
        assert self.process is not None and self.process.stdout is not None
        stream = self.process.stdout
        deadline = time.monotonic() + 15
        buffer = bytearray()
        while time.monotonic() < deadline:
            ready, _, _ = select.select([stream], [], [], max(0, deadline - time.monotonic()))
            if not ready:
                break
            chunk = os.read(stream.fileno(), 4096)
            if not chunk:
                break
            buffer.extend(chunk)
            if len(buffer) > 16384:
                break
            if b"\n" in buffer:
                data: object = json.loads(buffer.split(b"\n", 1)[0])
                if isinstance(data, dict):
                    return data
                break
        raise ProviderError(f"{self.name}_helper_timeout_or_protocol_error")

    def check_credentials(self) -> CheckResult:
        self.close()
        try:
            self.process = subprocess.Popen(
                [sys.executable, "-m", self.module],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
                close_fds=True,
            )
            self._send(
                {
                    "identity": self.identity,
                    "mode": self.mode,
                    "attempted": self.attempted,
                    "request_id": self.request_id,
                }
            )
            data = self._receive()
            self.checked = data.get("success") is True
            result = CheckResult(
                self.checked,
                str(data["detail"]),
                data.get("gpu_count"),
                tuple(data.get("warnings", [])),
            )
            if not self.checked:
                self.close()
            return result
        except Exception:
            self.close()
            return CheckResult(False, f"{self.name}_helper_check_failed")

    def stop(self, dry: bool = False) -> StopResult:
        if dry:
            check = self.check_credentials()
            self.close()
            return StopResult(
                check.success,
                f"noop_{self.name}_read_permission_check" if check.success else check.detail,
            )
        if not self.checked or self.process is None or self.process.poll() is not None:
            self.close()
            return StopResult(False, "fresh_preflight_required")
        self.checked = False
        try:
            self.attempted = True
            self._send({"operation": "stop"})
            data = self._receive()
            return StopResult(
                data.get("success") is True,
                str(data["detail"]),
                data.get("retryable") is True,
                data.get("confirmed") is True,
            )
        except Exception:
            return StopResult(False, f"{self.name}_helper_delivery_unknown", True)
        finally:
            self.close()

    def close(self) -> None:
        self.checked = False
        process, self.process = self.process, None
        if process is None:
            return
        if process.stdin is not None:
            try:
                process.stdin.close()  # EOF never authorizes an action.
            except BrokenPipeError:
                pass
        try:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=1)
        except (ProcessLookupError, PermissionError, subprocess.TimeoutExpired):
            pass
        if process.stdout is not None:
            process.stdout.close()


def serve(factory: Callable[[dict[str, str], str], Any]) -> None:
    try:
        data = json.loads(sys.stdin.readline(16384))
        provider = factory(data["identity"], data["mode"])
        if hasattr(provider, "request_id") and "request_id" in data:
            request_id = str(uuid.UUID(data["request_id"]))
            if int(uuid.UUID(request_id)) == 0:
                return
            provider.request_id = request_id
        provider.attempted = data.get("attempted") is True
        check = provider.check_credentials()
        print(json.dumps(asdict(check)), flush=True)
        if not check.success:
            return
        ready, _, _ = select.select([sys.stdin], [], [], 15)
        if ready:
            command = json.loads(sys.stdin.readline(1024))
            if command == {"operation": "stop"}:
                print(json.dumps(asdict(provider.stop())), flush=True)
    except Exception:
        # Never print a traceback, signed request, environment or SDK exception.
        return
