import json

from idlestop.cost import PriceQuote, amount
from idlestop.diagnose import DiagnosisWindow, Finding, GpuEvidence, ProcessEvidence
from idlestop.diagnosis_reporting import summarize_diagnoses
from idlestop.reporting import build_report
from idlestop.storage import Storage


def partial(start=0, duration=300):
    return DiagnosisWindow(
        start=start,
        end=start + duration,
        gpu_count=2,
        assigned_inventory_verified=True,
        rules={"window": 300},
        gpus=[
            GpuEvidence(
                uuid="GPU-1",
                index=1,
                observed_seconds=duration,
                idle_seconds=duration,
                partial_idle_seconds=duration,
            )
        ],
        findings=[Finding(kind="partial_gpu", gpu_uuid="GPU-1", gpu_index=1)],
    )


def test_partial_gpu_equal_allocation_never_changes_machine_totals(tmp_path):
    db = Storage(tmp_path)
    for start, rate in [(0, 2), (300, 4)]:
        db.record_diagnosis(
            "test", partial(start), PriceQuote(amount(rate), "none", f"rate {rate}")
        )
    report = build_report(db, "all", now=600)
    assert report["estimated_waste_dollars"] == report["estimated_saved_dollars"] == "0.00"
    assert report["diagnosis_window_count"] == 2
    finding = report["findings"][0]
    assert finding["estimated_allocated_idle_dollars"] == "0.25"
    assert finding["evidence"]["idle_with_busy_peer_seconds"] == 600
    assert finding["evidence"]["idle_fraction"] == 1
    assert len(finding["historical_price_quotes"]) == 2
    what_if = build_report(db, "all", now=600, price_override=6)
    assert what_if["findings"][0]["estimated_allocated_idle_dollars"] == "0.50"
    assert what_if["findings"][0]["is_what_if"]
    assert what_if["findings"][0]["historical_price_quotes"] == finding["historical_price_quotes"]
    assert build_report(db, "all", now=600)["findings"] == report["findings"]
    db.close()


def test_report_boundary_clipping_is_explicit_and_does_not_invent_full_windows():
    quote = PriceQuote(amount(2), "none", "synthetic").to_dict()
    rows = [("s", partial(0), quote), ("s", partial(300), quote)]
    result = summarize_diagnoses(rows, 150, 450)
    finding = result["findings"][0]
    assert finding["estimated_allocated_idle_dollars"] == "0.08"
    assert finding["evidence"]["window_seconds_in_range"] == 300
    assert finding["evidence"]["observed_seconds"] == 300
    assert finding["evidence"]["range_clipping_approximate"]
    assert finding["first_window_start"] == 0 and finding["last_window_end"] == 600
    assert summarize_diagnoses(rows, 600, 1000)["findings"] == []


def test_unpriced_exposure_separate_subtotal_and_explicit_zero():
    rows = [
        ("s", partial(), PriceQuote(amount(2), "none", "priced").to_dict()),
        ("s", partial(300), PriceQuote(None, "none", "unknown").to_dict()),
    ]
    finding = summarize_diagnoses(rows, 0, 600)["findings"][0]
    assert finding["estimated_allocated_idle_dollars"] is None
    assert finding["priced_allocation_subtotal_dollars"] == "0.08"
    assert finding["unpriced_partial_idle_seconds"] == 300
    assert finding["finding"].startswith("Unpriced")
    assert (
        summarize_diagnoses(rows, 0, 600, amount(0))["findings"][0][
            "estimated_allocated_idle_dollars"
        ]
        == "0.00"
    )


def process_window(kind, start=0, birth=None):
    process = (
        None
        if kind == "short_bursts"
        else ProcessEvidence(
            pid=123,
            start_time_ticks=birth,
            program="python",
            cpu_known_seconds=300,
            cpu_high_seconds=300,
            cpu_percent_seconds=28500,
            max_memory_mb=20480,
        )
    )
    return DiagnosisWindow(
        start=start,
        end=start + 300,
        gpu_count=1,
        rules={"window": 300},
        gpus=[
            GpuEvidence(
                uuid="GPU-0",
                index=0,
                observed_seconds=300,
                idle_seconds=180,
                util_percent_seconds=7500,
                short_cycles=8,
            )
        ],
        findings=[Finding(kind=kind, gpu_uuid="GPU-0", gpu_index=0, process=process)],
    )


def test_process_findings_plain_english_actions_and_no_identity_merging():
    quote = PriceQuote(None, "none", "unknown").to_dict()
    rows = [
        ("s1", process_window("memory_holding"), quote),
        ("s1", process_window("memory_holding", 300, 42), quote),
        ("s2", process_window("memory_holding", 600, 42), quote),
        ("s1", process_window("data_loading", 900, 42), quote),
        ("s1", process_window("short_bursts", 1200), quote),
    ]
    results = summarize_diagnoses(rows, 0, 1500)["findings"]
    assert len(results) == 5
    loading = next(f for f in results if f["kind"] == "data_loading")
    assert "likely data-loading bottleneck" in loading["finding"]
    assert "num_workers" in loading["suggested_fix"] and "prefetch" in loading["suggested_fix"]
    assert loading["evidence"]["mean_process_cpu_percent_one_core"] == 95
    assert any("forgotten process or notebook" in f["finding"] for f in results)
    assert any("larger batch size" in f["suggested_fix"] for f in results)
    assert all(f["estimated_allocated_idle_dollars"] is None for f in results)
    assert "argv" not in json.dumps(results) and "username" not in json.dumps(results)


def test_no_findings_and_daemon_cost_path_does_not_query_diagnosis(tmp_path, monkeypatch):
    db = Storage(tmp_path)
    assert build_report(db, "all", now=1000)["findings"] == []
    monkeypatch.setattr(db, "diagnoses", lambda *a: (_ for _ in ()).throw(AssertionError("query")))
    result = build_report(db, "all", now=1000, include_findings=False)
    assert "findings" not in result and result["estimated_waste_dollars"] == "0.00"
    db.close()


def test_unverified_inventory_withholds_dollars_even_under_what_if():
    window = partial()
    window.assigned_inventory_verified = False
    records = [("s", window, PriceQuote(amount(2), "none", "known rate").to_dict())]
    for override in (None, amount(9), amount(0)):
        finding = summarize_diagnoses(records, 0, 300, override)["findings"][0]
        assert finding["estimated_allocated_idle_dollars"] is None
        assert finding["unverified_inventory_partial_idle_seconds"] == 300
        assert "inventory unverified" in finding["finding"]
        assert not finding["allocation_snapshots"][0]["assigned_inventory_verified"]
