import json
import socket

import pytest
from typer.testing import CliRunner

from idlestop.cli import app
from idlestop.cost import PriceQuote, amount
from idlestop.diagnose import DiagnosisWindow, Finding, GpuEvidence
from idlestop.storage import Storage

runner = CliRunner()


@pytest.mark.parametrize(
    "name,expected",
    [
        ("forgotten_jupyter", "process holding memory while idle"),
        ("spiky_dataloader_bound", "likely data-loading bottleneck"),
        ("multi_gpu_partial", "estimated allocation"),
    ],
)
def test_offline_demo_shows_findings_and_creates_no_home(tmp_path, monkeypatch, name, expected):
    def forbidden(*args, **kwargs):
        pytest.fail("demo attempted a network call")

    monkeypatch.setattr(socket.socket, "connect", forbidden)
    home = tmp_path / "absent"
    result = runner.invoke(
        app, ["demo", name, "--seconds", "0", "--price", "2", "--home", str(home)]
    )
    assert result.exit_code == 0, result.output
    text = " ".join(result.output.split())
    assert expected in text and "No machine was stopped" in text
    assert not home.exists()


def test_text_and_json_report_show_historical_findings_without_collecting_live_data(
    tmp_path, monkeypatch
):
    window = DiagnosisWindow(
        start=100,
        end=400,
        gpu_count=2,
        assigned_inventory_verified=True,
        rules={},
        gpus=[
            GpuEvidence(
                uuid="GPU-1",
                index=1,
                observed_seconds=300,
                idle_seconds=300,
                partial_idle_seconds=300,
            )
        ],
        findings=[Finding(kind="partial_gpu", gpu_uuid="GPU-1", gpu_index=1)],
    )
    db = Storage(tmp_path)
    db.record_diagnosis("test", window, PriceQuote(amount(2), "none", "synthetic"))
    db.close()
    monkeypatch.setattr(
        "idlestop.host.ProcessCpuCollector.collect", lambda *a: pytest.fail("live read")
    )
    result = runner.invoke(app, ["report", "--all", "--home", str(tmp_path)])
    assert result.exit_code == 0 and "$0.08 estimated allocation" in result.output
    text = " ".join(result.output.split())
    assert "smaller instance" in text and "never added to machine waste" in text
    result = runner.invoke(app, ["report", "--all", "--json", "--home", str(tmp_path)])
    payload = json.loads(result.output)
    assert payload["schema_version"] == 2 and payload["diagnosis_schema_version"] == 1
    assert payload["findings"][0]["estimated_allocated_idle_dollars"] == "0.08"
    assert payload["estimated_waste_dollars"] == "0.00"


def test_empty_report_and_demo_cost_regression(tmp_path):
    home = tmp_path / "missing"
    report = runner.invoke(app, ["report", "--all", "--home", str(home)])
    assert report.exit_code == 0 and "No qualifying findings" in report.output and not home.exists()
    demo = runner.invoke(app, ["demo", "--seconds", "0", "--price", "2"])
    assert demo.exit_code == 0
    assert "waste: $15.00" in demo.output and "would-have-saved: $14.67" in demo.output


def test_demo_positional_scenario_and_legacy_option_are_compatible():
    result = runner.invoke(app, ["demo", "--scenario", "spiky_dataloader_bound", "--seconds", "0"])
    assert result.exit_code == 0 and "likely data-loading bottleneck" in " ".join(
        result.output.split()
    )
    result = runner.invoke(
        app, ["demo", "active_training", "--scenario", "forgotten_jupyter", "--seconds", "0"]
    )
    assert result.exit_code == 2 and "Choose one scenario" in result.output


def test_invalid_diagnosis_window_reports_exact_field_without_input_values(tmp_path):
    (tmp_path / "config.yaml").write_text("diagnosis:\n  window: 1s\n")
    result = runner.invoke(app, ["start", "--home", str(tmp_path)])
    assert result.exit_code == 2 and "diagnosis.window" in result.output
    assert "1s" not in result.output
