"""Responsive shell subprocesses with bounded capture and process-group cleanup."""

from __future__ import annotations

import os
import re
import signal
import subprocess
from dataclasses import dataclass
from typing import IO


def secret_values(references: list[str] | None = None) -> tuple[str, ...]:
    names = set(references or [])
    names.update(
        name
        for name in os.environ
        if re.search(r"KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL|WEBHOOK|TOPIC", name, re.I)
    )
    return tuple(sorted({os.environ[n] for n in names if os.environ.get(n)}, key=len, reverse=True))


def redact(text: str | bytes, secrets: tuple[str, ...], truncated: bool = False) -> str:
    # Redact the captured bytes before decoding: the capture limit can split a
    # UTF-8 character, and replacement decoding would destroy the matching prefix.
    data = text.encode("utf-8", errors="surrogateescape") if isinstance(text, str) else text
    values = sorted(
        (value.encode("utf-8", errors="surrogateescape") for value in secrets),
        key=len,
        reverse=True,
    )
    for value in values:
        data = data.replace(value, b"[REDACTED]")
        # A capture limit may cut a known secret in half at the end of a stream.
        for length in range(min(len(value) - 1, len(data)) if truncated else 0, 0, -1):
            if data.endswith(value[:length]):
                data = data[:-length] + b"[REDACTED]"
                break
    return data.decode("utf-8", errors="replace")


@dataclass(frozen=True)
class CommandResult:
    success: bool
    detail: str
    stdout: str
    stderr: str


class Command:
    """Poll without blocking sampling; timeout/cancel applies to the process group.

    Never log the command string or raw exception. Captured output is user code:
    known environment secrets are redacted, but arbitrary secrets are unknowable.
    """

    def __init__(
        self, command: str, now: float, timeout: float, references: list[str] | None = None
    ) -> None:
        self.deadline = now + timeout
        self.kill_at: float | None = None
        self.detail: str | None = None
        self.secrets = secret_values(references)
        self.buffers = [bytearray(), bytearray()]
        self.streams: list[IO[bytes]] = []
        self.process: subprocess.Popen[bytes] | None = None
        self.result: CommandResult | None = None
        self.group_done = False
        try:
            self.process = subprocess.Popen(
                ["/bin/sh", "-c", command],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                start_new_session=True,
                close_fds=True,
            )
            assert self.process.stdout is not None and self.process.stderr is not None
            self.streams = [self.process.stdout, self.process.stderr]
            for stream in self.streams:
                os.set_blocking(stream.fileno(), False)
        except OSError:
            self.result = CommandResult(False, "spawn_failed", "", "")

    def _signal(self, signum: int) -> None:
        if self.process is not None:
            try:
                os.killpg(self.process.pid, signum)
            except ProcessLookupError:
                pass
            except PermissionError:
                self.detail = self.detail or "process_group_cleanup_denied"

    def _group_alive(self) -> bool:
        assert self.process is not None
        try:
            os.killpg(self.process.pid, 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            self.detail = self.detail or "process_group_visibility_denied"
            return True

    def cancel(self, now: float, detail: str = "cancelled") -> None:
        if self.result is None and self.kill_at is None:
            self.detail = detail
            self.kill_at = now + 1
            self._signal(signal.SIGTERM)

    def _drain(self) -> None:
        for stream, buffer in zip(self.streams, self.buffers):
            # Drain and discard excess so a chatty subprocess cannot deadlock or
            # allocate unbounded RAM. Limit per tick to keep sampling responsive.
            for _ in range(16):
                try:
                    chunk = os.read(stream.fileno(), 8192)
                except BlockingIOError:
                    break
                if not chunk:
                    break
                if len(buffer) < 8192:
                    buffer.extend(chunk[: 8192 - len(buffer)])

    def poll(self, now: float) -> CommandResult | None:
        if self.result is not None:
            return self.result
        assert self.process is not None
        self._drain()
        code = self.process.poll()
        alive = code is None or self._group_alive()
        if not alive:
            self.group_done = True
        if now >= self.deadline and alive:
            self.cancel(now, "timeout")
        if self.kill_at is not None:
            if alive and now < self.kill_at:
                return None
            # Kill remaining children even if the shell exited after SIGTERM.
            if alive:
                self._signal(signal.SIGKILL)
                self.group_done = True
            code = self.process.poll()
        elif code is not None and alive:
            # A shell exiting zero cannot certify a still-running background
            # checkpoint. Wait for its group, or fail/kill at the timeout.
            return None
        if code is None:
            return None
        self._drain()
        output = [redact(bytes(b), self.secrets, len(b) == 8192)[:4096] for b in self.buffers]
        self.result = CommandResult(
            code == 0 and self.detail is None,
            self.detail or ("ok" if code == 0 else "nonzero_exit"),
            output[0],
            output[1],
        )
        for stream in self.streams:
            stream.close()
        return self.result

    def close(self) -> None:
        """Best-effort group cleanup; denied cleanup never counts as hook success."""
        if self.process is not None:
            if not self.group_done:
                self._signal(signal.SIGKILL)
                self.group_done = True
            try:
                self.process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                pass
        for stream in self.streams:
            stream.close()
