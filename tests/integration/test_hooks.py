"""Real harmless subprocess contracts; pure policy tests use no real sleeps."""

import os
import sys
import time

import pytest

from idlestop.hooks import Command, redact


def wait_result(command, now=0):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        result = command.poll(now)
        if result is not None:
            return result
        time.sleep(0.005)
    raise AssertionError("Subprocess did not finish")


def test_capture_is_bounded_and_known_secrets_redacted(monkeypatch):
    # Explicit synthetic credential, never a real endpoint or credential.
    monkeypatch.setenv("FAKE_HOOK_TOKEN", "synthetic-token-for-hook-test")
    command = Command("printf '%s' \"$FAKE_HOOK_TOKEN\"; printf 'diagnostic' >&2", 0, 5)
    try:
        result = wait_result(command)
        assert result.success and result.stdout == "[REDACTED]"
        assert result.stderr == "diagnostic"
    finally:
        command.close()
    command = Command(f"{sys.executable} -c 'print(\"x\" * 100000)'", 0, 5)
    try:
        assert len(wait_result(command).stdout) == 4096
    finally:
        command.close()


def test_failure_timeout_cancel_and_spawn_error(monkeypatch):
    command = Command("exit 7", 0, 5)
    assert wait_result(command).detail == "nonzero_exit"
    command.close()
    command = Command("sleep 30", 0, 1)
    assert command.poll(2) is None
    result = wait_result(command, 4)
    assert not result.success and result.detail == "timeout"
    command.close()
    command = Command("sleep 30", 0, 60)
    command.cancel(0)
    assert wait_result(command, 2).detail == "cancelled"
    command.close()
    monkeypatch.setattr(
        "idlestop.hooks.subprocess.Popen", lambda *a, **k: (_ for _ in ()).throw(OSError())
    )
    assert Command("irrelevant", 0, 1).poll(1).detail == "spawn_failed"


def test_truncated_secret_is_not_logged():
    assert redact("prefixlong-secr", ("long-secret-value",), True) == "prefix[REDACTED]"


@pytest.mark.parametrize("descriptor,field", [(1, "stdout"), (2, "stderr")])
def test_secret_prefix_cut_inside_utf8_character_is_redacted(monkeypatch, descriptor, field):
    # The capture ends after the first byte of é, not on a character boundary.
    prefix = "synthetic-sensitive-prefix-"
    secret = prefix + "a" * (8191 - len(prefix)) + "é-private-suffix"
    monkeypatch.setenv("FAKE_UNICODE_TOKEN", secret)
    command = Command(
        f"{sys.executable} -c 'import os; "
        f'os.write({descriptor}, os.environ["FAKE_UNICODE_TOKEN"].encode())\'',
        0,
        5,
    )
    try:
        result = wait_result(command)
        assert getattr(result, field) == "[REDACTED]"
    finally:
        command.close()


def test_timeout_kills_children_in_process_group(tmp_path):
    pidfile = tmp_path / "child.pid"
    command = Command(f"sleep 30 & echo $! > '{pidfile}'; wait", 0, 1)
    deadline = time.monotonic() + 5
    while not pidfile.exists() and time.monotonic() < deadline:
        time.sleep(0.005)
    child = int(pidfile.read_text())
    command.poll(2)
    wait_result(command, 4)
    command.close()
    # SIGKILL sends a signal; Popen.wait reaps only the direct shell, not its child.
    # https://docs.python.org/3/library/subprocess.html#subprocess.Popen.kill
    # Wait for the observable child exit instead of assuming synchronous delivery.
    # Linux may retain an orphan zombie, which is no longer executing work.
    path = f"/proc/{child}/stat"
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        if os.path.exists(path):
            try:
                with open(path) as stream:
                    state = stream.read().rsplit(")", 1)[1].split()[0]
                if state == "Z":
                    return
            except FileNotFoundError:
                return
        try:
            os.kill(child, 0)
        except ProcessLookupError:
            return
        time.sleep(0.005)
    raise AssertionError("Child still executing after process-group timeout cleanup")


def test_zero_exit_shell_with_background_child_is_not_hook_success(tmp_path):
    pidfile = tmp_path / "background.pid"
    command = Command(f"sleep 30 & echo $! > '{pidfile}'; exit 0", 0, 1)
    deadline = time.monotonic() + 5
    while not pidfile.exists() and time.monotonic() < deadline:
        time.sleep(0.005)
    assert command.poll(0) is None
    command.poll(2)
    result = wait_result(command, 4)
    assert not result.success and result.detail == "timeout"
    command.close()
