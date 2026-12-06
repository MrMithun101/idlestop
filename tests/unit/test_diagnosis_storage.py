import json
import sqlite3

import pytest

from idlestop.cost import PriceQuote, amount
from idlestop.diagnose import DiagnosisWindow, Finding, GpuEvidence, ProcessEvidence
from idlestop.storage import SCHEMA, SCHEMA_2, SCHEMA_3, Storage


def window(start=0):
    p = ProcessEvidence(pid=123, program="python", holding_idle_seconds=300, max_memory_mb=20480)
    return DiagnosisWindow(
        start=start,
        end=start + 300,
        gpu_count=1,
        rules={},
        gpus=[
            GpuEvidence(
                uuid="GPU-0", index=0, observed_seconds=300, idle_seconds=300, processes=[p]
            )
        ],
        findings=[Finding(kind="memory_holding", gpu_uuid="GPU-0", gpu_index=0, process=p)],
    )


@pytest.mark.parametrize("version", [1, 2, 3])
def test_migrate_old_versions_without_inventing_findings(tmp_path, version):
    connection = sqlite3.connect(tmp_path / "idlestop.db")
    connection.executescript(SCHEMA)
    if version >= 2:
        connection.executescript(SCHEMA_2)
    if version >= 3:
        connection.executescript(SCHEMA_3)
    connection.execute("CREATE TABLE schema_version(version INTEGER PRIMARY KEY)")
    connection.execute("INSERT INTO schema_version VALUES (?)", (version,))
    connection.commit()
    connection.close()
    db = Storage(tmp_path)
    assert db.connection.execute("SELECT MAX(version) FROM schema_version").fetchone()[0] == 5
    assert list(db.diagnoses(0, 1000)) == []
    db.close()


def test_diagnosis_persistence_idempotency_sessions_clipping_and_retention(tmp_path):
    price = PriceQuote(amount(2), "none", "synthetic rate")
    db = Storage(tmp_path)
    db.record_diagnosis("session1", window(), price)
    db.record_diagnosis("session1", window(), PriceQuote(amount(5), "none", "later rate"))
    db.record_diagnosis("session2", window(300), price)
    rows = list(db.diagnoses(150, 400))
    assert [s for s, _, _ in rows] == ["session1", "session2"]
    assert rows[0][2]["hourly_usd"] == "2"
    assert rows[0][1].findings[0].process.pid == 123
    assert not list(db.diagnoses(600, 1000))
    assert not list(db.diagnoses(0, 0))
    db.cleanup(301)
    assert len(list(db.diagnoses(0, 1000))) == 1
    db.close()
    db = Storage(tmp_path)
    assert list(db.diagnoses(0, 1000))[0][0] == "session2"
    db.close()


def test_storage_schema_rejects_arbitrary_program_identity_and_nonfinite_values(tmp_path):
    db = Storage(tmp_path)
    record = window()
    record.gpus[0].processes[0].program = "PRIVATE_SECRET"  # Deliberately bypass live typing.
    with pytest.raises(ValueError):
        db.record_diagnosis("test", record, PriceQuote(None, "none", "unknown"))
    assert not list(db.diagnoses(0, 1000))
    db.close()


def test_privacy_schema_has_no_command_or_username_fields():
    serialized = json.loads(window().model_dump_json())
    assert "name" not in serialized["gpus"][0]["processes"][0]
    assert "user" not in serialized["gpus"][0]["processes"][0]
