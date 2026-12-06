"""Helper IPC and real synthetic subprocesses, never real cloud SDK requests."""

import io
import json
import subprocess
import sys

from idlestop.providers.aws_helper import AwsHelperProvider, main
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
        "idlestop.providers.aws_helper.subprocess.Popen",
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


def test_child_requires_explicit_second_message(monkeypatch, capsys):
    actions = []

    class Synthetic:
        def __init__(self, *args):
            pass

        def check_credentials(self):
            return CheckResult(True, "synthetic", 1)

        def stop(self):
            actions.append("released")
            return StopResult(True, "synthetic")

    monkeypatch.setattr("idlestop.providers.aws.AwsProvider", Synthetic)
    monkeypatch.setattr(
        "idlestop.providers.aws_helper.select.select", lambda *args: ([sys.stdin], [], [])
    )
    initial = json.dumps({"identity": {}, "mode": "stop"}) + "\n"
    monkeypatch.setattr(sys, "stdin", io.StringIO(initial))
    main()
    assert not actions and '"success": true' in capsys.readouterr().out
    monkeypatch.setattr(sys, "stdin", io.StringIO(initial + '{"operation":"stop"}\n'))
    main()
    assert actions == ["released"]


def test_helper_spawn_failure_is_categorical(monkeypatch):
    monkeypatch.setattr(
        "idlestop.providers.aws_helper.subprocess.Popen",
        lambda *a, **k: (_ for _ in ()).throw(OSError("synthetic secret")),
    )
    provider = AwsHelperProvider({"instance_id": "synthetic", "region": "synthetic"})
    assert provider.check_credentials().detail == "aws_helper_check_failed"
