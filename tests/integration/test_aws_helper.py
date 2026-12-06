"""Helper IPC and real synthetic subprocesses, never real cloud SDK requests."""

import io
import json
import subprocess
import sys

import pytest

from idlestop.providers.aws_helper import AwsHelperProvider
from idlestop.providers.base import CheckResult, StopResult


def test_helper_handshake_never_releases_action_during_noop(tmp_path, monkeypatch):
    # Synthetic helper exercises real pipes/process cleanup, with no SDK or API.
    marker = tmp_path / "released"
    script = tmp_path / "synthetic_helper.py"
    script.write_text(
        "import sys,json\n"
        "json.loads(sys.stdin.readline())\n"
        "print(json.dumps({'success':True,'detail':'synthetic_check','gpu_count':1}),flush=True)\n"
        "command=sys.stdin.readline()\n"
        f"marker={str(marker)!r}\n"
        "if command and json.loads(command)=={'operation':'stop'}:\n"
        " open(marker,'w').write('synthetic action only')\n"
        " print(json.dumps({'success':True,'detail':'synthetic_accepted'}),flush=True)\n"
    )
    popen = subprocess.Popen
    monkeypatch.setattr(
        "idlestop.providers.process.subprocess.Popen",
        lambda args, **kwargs: popen([sys.executable, str(script)], **kwargs),
    )
    provider = AwsHelperProvider(
        {"instance_id": "synthetic-instance", "region": "synthetic-region"}
    )
    assert provider.stop(dry=True).success
    assert not marker.exists() and provider.process is None
    assert provider.check_credentials().gpu_count == 1
    assert provider.process is not None and not marker.exists()
    assert provider.stop().success and marker.exists()
    assert provider.process is None and not provider.stop().success


@pytest.mark.parametrize("cloud", ["aws", "gcp"])
def test_child_requires_explicit_second_message(monkeypatch, capsys, cloud):
    if cloud == "aws":
        from idlestop.providers.aws_helper import main
    else:
        from idlestop.providers.gcp_helper import main
    actions = []

    class Synthetic:
        def __init__(self, *args):
            self.request_id = "initial"

        def check_credentials(self):
            assert self.request_id == "11111111-1111-4111-8111-111111111111"
            return CheckResult(True, "synthetic", 1)

        def stop(self):
            actions.append("released")
            return StopResult(True, "synthetic")

    monkeypatch.setattr(
        f"idlestop.providers.{cloud}.{'AwsProvider' if cloud == 'aws' else 'GcpProvider'}",
        Synthetic,
    )
    monkeypatch.setattr(
        "idlestop.providers.process.select.select", lambda *args: ([sys.stdin], [], [])
    )
    initial = (
        json.dumps(
            {"identity": {}, "mode": "stop", "request_id": "11111111-1111-4111-8111-111111111111"}
        )
        + "\n"
    )
    monkeypatch.setattr(sys, "stdin", io.StringIO(initial))
    main()
    assert not actions and '"success": true' in capsys.readouterr().out
    monkeypatch.setattr(sys, "stdin", io.StringIO(initial + '{"operation":"stop"}\n'))
    main()
    assert actions == ["released"]


def test_helper_spawn_failure_is_categorical(monkeypatch):
    monkeypatch.setattr(
        "idlestop.providers.process.subprocess.Popen",
        lambda *a, **k: (_ for _ in ()).throw(OSError("synthetic secret")),
    )
    provider = AwsHelperProvider({"instance_id": "synthetic", "region": "synthetic"})
    assert provider.check_credentials().detail == "aws_helper_check_failed"
