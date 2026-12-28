import json
import logging
import sqlite3
import subprocess
import sys
from pathlib import Path

from app import db, ingest

ROOT = Path(__file__).resolve().parent.parent
BUNDLE = ROOT / "data" / "fhir" / "demo_bundle.json"
TABLES = ["raw_fhir_resources", "patients", "appointments", "conditions", "observations", "encounters"]


def _bundle(*resources):
    return {"resourceType": "Bundle", "type": "collection", "entry": [{"resource": r} for r in resources]}


def _conn():
    conn = sqlite3.connect(":memory:")
    db.init_db(conn)
    return conn


def _counts(conn):
    return {t: conn.execute("SELECT COUNT(*) FROM " + t).fetchone()[0] for t in TABLES}


def _demo():
    return json.loads(BUNDLE.read_text(encoding="utf-8"))


def test_init_db_creates_tables_and_is_repeatable():
    conn = _conn()
    db.init_db(conn)
    names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert set(TABLES) <= names
    cols = {r[1] for r in conn.execute("PRAGMA table_info(raw_fhir_resources)")}
    assert {"resource_type", "resource_id", "payload", "loaded_at"} <= cols


def test_db_path_env_var(monkeypatch, tmp_path):
    monkeypatch.setenv("HUDDLE_DB", str(tmp_path / "x.db"))
    assert db.db_path() == tmp_path / "x.db"
    monkeypatch.delenv("HUDDLE_DB")
    assert db.db_path().name == "huddle.db"


def test_demo_bundle_loads_every_resource_raw():
    conn = _conn()
    bundle = _demo()
    ingest.load_bundle(conn, bundle)
    assert _counts(conn)["raw_fhir_resources"] == len(bundle["entry"])
    row = conn.execute("SELECT payload FROM raw_fhir_resources WHERE resource_id='pt01'").fetchone()
    assert json.loads(row[0])["resourceType"] == "Patient"


def test_demo_bundle_normalizes_every_clinical_resource():
    conn = _conn()
    bundle = _demo()
    ingest.load_bundle(conn, bundle)
    want = {}
    for e in bundle["entry"]:
        t = e["resource"]["resourceType"]
        want[t] = want.get(t, 0) + 1
    counts = _counts(conn)
    assert counts["patients"] == want["Patient"]
    assert counts["appointments"] == want["Appointment"]
    assert counts["conditions"] == want["Condition"]
    assert counts["observations"] == want["Observation"]
    assert counts["encounters"] == want["Encounter"]


def test_field_mapping():
    conn = _conn()
    ingest.load_bundle(
        conn,
        _bundle(
            {"resourceType": "Patient", "id": "p1", "gender": "female", "birthDate": "1950-02-03"},
            {
                "resourceType": "Appointment",
                "id": "a1",
                "start": "2027-01-04T09:00:00Z",
                "participant": [
                    {"actor": {"reference": "Patient/p1"}},
                    {"actor": {"reference": "Practitioner/pr1"}},
                ],
            },
            {
                "resourceType": "Condition",
                "id": "c1",
                "subject": {"reference": "Patient/p1"},
                "code": {"coding": [{"system": "icd", "code": "E11.9"}]},
            },
            {
                "resourceType": "Observation",
                "id": "o1",
                "subject": {"reference": "Patient/p1"},
                "code": {"coding": [{"system": "loinc", "code": "4548-4"}]},
                "effectiveDateTime": "2026-10-01T08:00:00Z",
                "valueQuantity": {"value": 7.5, "unit": "%"},
            },
            {
                "resourceType": "Encounter",
                "id": "e1",
                "subject": {"reference": "Patient/p1"},
                "class": {"code": "AMB"},
                "period": {"start": "2026-01-01T09:00:00Z", "end": "2026-01-01T10:00:00Z"},
                "type": [
                    {"coding": [{"system": ingest.HCPCS_SYSTEM, "code": "G0438"}]},
                    {"coding": [{"system": ingest.HCPCS_SYSTEM, "code": "G0439"}]},
                    {"coding": [{"system": "other", "code": "99213"}]},
                ],
            },
        ),
    )
    assert conn.execute("SELECT birth_date, sex FROM patients WHERE id='p1'").fetchone() == (
        "1950-02-03",
        "female",
    )
    assert conn.execute("SELECT start_time, patient_id, practitioner_id FROM appointments").fetchone() == (
        "2027-01-04T09:00:00Z",
        "p1",
        "pr1",
    )
    assert conn.execute("SELECT patient_id, icd10_code FROM conditions").fetchone() == ("p1", "E11.9")
    assert conn.execute(
        "SELECT patient_id, loinc_code, value, unit, effective_date FROM observations"
    ).fetchone() == ("p1", "4548-4", 7.5, "%", "2026-10-01T08:00:00Z")
    row = conn.execute("SELECT patient_id, class_code, start_time, end_time, hcpcs_codes FROM encounters")
    row = row.fetchone()
    assert row[:4] == ("p1", "AMB", "2026-01-01T09:00:00Z", "2026-01-01T10:00:00Z")
    assert json.loads(row[4]) == ["G0438", "G0439"]


def test_load_twice_keeps_row_counts():
    conn = _conn()
    bundle = _demo()
    ingest.load_bundle(conn, bundle)
    first = _counts(conn)
    ingest.load_bundle(conn, bundle)
    assert _counts(conn) == first


def test_invalid_resource_is_kept_raw_skipped_and_logged(caplog):
    conn = _conn()
    bad = {"resourceType": "Observation", "id": "obs-bad", "subject": {"reference": "Patient/p1"}}
    good = {"resourceType": "Patient", "id": "p1", "gender": "male", "birthDate": "1960-01-01"}
    with caplog.at_level(logging.WARNING, logger="app.ingest"):
        stats = ingest.load_bundle(conn, _bundle(bad, good))
    counts = _counts(conn)
    assert counts["raw_fhir_resources"] == 2
    assert counts["observations"] == 0
    assert counts["patients"] == 1  # the load kept going
    assert stats["skipped"] == 1
    assert any("obs-bad" in r.getMessage() for r in caplog.records)


def test_malformed_shape_does_not_stop_load(caplog):
    conn = _conn()
    weird = {"resourceType": "Encounter", "id": "enc-weird", "subject": "oops", "class": [], "period": 3}
    with caplog.at_level(logging.WARNING, logger="app.ingest"):
        ingest.load_bundle(conn, _bundle(weird))
    assert _counts(conn)["raw_fhir_resources"] == 1
    assert _counts(conn)["encounters"] == 0
    assert any("enc-weird" in r.getMessage() for r in caplog.records)


def test_other_resource_types_are_kept_raw_only():
    conn = _conn()
    ingest.load_bundle(conn, _bundle({"resourceType": "Practitioner", "id": "pr1"}))
    assert _counts(conn)["raw_fhir_resources"] == 1


def test_script_loads_bundle(tmp_path):
    dbfile = tmp_path / "t.db"
    env = {"HUDDLE_DB": str(dbfile), "PATH": ""}
    subprocess.run([sys.executable, str(ROOT / "scripts" / "load.py"), str(BUNDLE)], check=True, env=env)
    conn = sqlite3.connect(dbfile)
    assert _counts(conn)["raw_fhir_resources"] == len(_demo()["entry"])
