import json
import logging
import sqlite3
from pathlib import Path

import pytest

from app import db, huddle, ingest, rules

ROOT = Path(__file__).resolve().parent.parent
BUNDLE = ROOT / "data" / "fhir" / "demo_bundle.json"
DAY = "2027-01-04"


def _conn():
    conn = sqlite3.connect(":memory:")
    db.init_db(conn)
    return conn


def _patient(conn, pid, birth="1950-01-01", appt=True):
    if birth is not None:
        conn.execute("INSERT INTO patients VALUES (?, ?, 'female')", (pid, birth))
    if appt:
        conn.execute(
            "INSERT INTO appointments VALUES (?, ?, ?, 'pr1')", ("appt-" + pid, DAY + "T09:00:00Z", pid)
        )


def _enc(conn, pid, eid, cls, start, hcpcs=()):
    conn.execute(
        "INSERT INTO encounters VALUES (?, ?, ?, ?, NULL, ?)", (eid, pid, cls, start, json.dumps(list(hcpcs)))
    )


def _dm(conn, pid, code="E11.9"):
    conn.execute("INSERT INTO conditions VALUES (?, ?, ?)", ("c-" + pid, pid, code))


def _a1c(conn, pid, when, code="4548-4"):
    conn.execute("INSERT INTO observations VALUES (?, ?, ?, 7.0, '%', ?)", ("o-" + pid, pid, code, when))


def _rule_ids(conn, pid=None):
    sql = "SELECT rule_id FROM huddle_items"
    args = ()
    if pid:
        sql += " WHERE patient_id = ?"
        args = (pid,)
    return sorted(r[0] for r in conn.execute(sql, args))


def test_rules_file_has_three_versioned_rules():
    loaded = rules.load_rules()
    assert [r["id"] for r in loaded] == ["awv_due", "a1c_overdue", "recent_acute_visit"]
    for r in loaded:
        assert {"id", "version", "name", "action"} <= set(r)
    assert {r["action"] for r in loaded} == {
        "Schedule Annual Wellness Visit",
        "Order HbA1c",
        "Review discharge and call patient",
    }


# --- awv_due -----------------------------------------------------------------


def test_awv_due_triggers_for_65_plus_without_recent_awv():
    conn = _conn()
    _patient(conn, "p1", birth="1960-01-04")  # turns 67 on the huddle date
    _enc(conn, "p1", "e1", "AMB", "2025-12-01T09:00:00Z", ["G0438"])  # over 12 months ago
    huddle.run_huddle(conn, DAY)
    assert _rule_ids(conn) == ["awv_due"]


def test_awv_due_does_not_trigger_with_recent_awv_young_or_turning_65_later():
    conn = _conn()
    _patient(conn, "recent")
    _enc(conn, "recent", "e1", "AMB", "2026-06-01T09:00:00Z", ["G0439"])
    _patient(conn, "young", birth="1990-01-01")
    _patient(conn, "almost", birth="1962-01-05")  # turns 65 the day after
    huddle.run_huddle(conn, DAY)
    assert _rule_ids(conn) == []


def test_awv_due_age_is_on_huddle_date_and_boundary_is_inclusive():
    conn = _conn()
    _patient(conn, "p65", birth="1962-01-04")  # exactly 65
    huddle.run_huddle(conn, DAY)
    assert _rule_ids(conn, "p65") == ["awv_due"]


def test_awv_due_ignores_non_awv_codes():
    conn = _conn()
    _patient(conn, "p1")
    _enc(conn, "p1", "e1", "AMB", "2026-09-01T09:00:00Z", ["99213"])
    huddle.run_huddle(conn, DAY)
    assert _rule_ids(conn) == ["awv_due"]


def test_awv_due_skips_patient_without_birth_date_and_logs(caplog):
    conn = _conn()
    _patient(conn, "nobirth", birth="")
    _patient(conn, "missing", birth=None)  # appointment but no patient row
    _patient(conn, "ok")
    with caplog.at_level(logging.WARNING):
        huddle.run_huddle(conn, DAY)
    assert _rule_ids(conn) == ["awv_due"]
    assert conn.execute("SELECT patient_id FROM huddle_items").fetchone() == ("ok",)
    text = " ".join(r.getMessage() for r in caplog.records)
    assert "nobirth" in text and "missing" in text


# --- a1c_overdue -------------------------------------------------------------


def test_a1c_overdue_triggers_without_recent_test():
    conn = _conn()
    _patient(conn, "never", birth="1990-01-01")
    _dm(conn, "never")
    _patient(conn, "old", birth="1990-01-01")
    _dm(conn, "old", "E11.65")
    _a1c(conn, "old", "2026-05-01T08:00:00Z")  # over 6 months before
    huddle.run_huddle(conn, DAY)
    assert _rule_ids(conn) == ["a1c_overdue", "a1c_overdue"]


def test_a1c_overdue_does_not_trigger_when_tested_or_not_diabetic():
    conn = _conn()
    _patient(conn, "tested", birth="1990-01-01")
    _dm(conn, "tested")
    _a1c(conn, "tested", "2026-10-01T08:00:00Z")
    _patient(conn, "other", birth="1990-01-01")
    _dm(conn, "other", "I10")
    _patient(conn, "wrong_obs", birth="1990-01-01")
    _dm(conn, "wrong_obs")
    _a1c(conn, "wrong_obs", "2026-10-01T08:00:00Z", code="2345-7")
    huddle.run_huddle(conn, DAY)
    # "wrong_obs" has a different lab, so only it is flagged.
    assert conn.execute("SELECT patient_id FROM huddle_items").fetchall() == [("wrong_obs",)]


# --- recent_acute_visit ------------------------------------------------------


def test_recent_acute_visit_triggers_for_emer_and_imp_after_last_amb():
    conn = _conn()
    for pid, cls in (("er", "EMER"), ("inp", "IMP")):
        _patient(conn, pid, birth="1990-01-01")
        _enc(conn, pid, "amb-" + pid, "AMB", "2026-11-01T09:00:00Z")
        _enc(conn, pid, "acute-" + pid, cls, "2026-11-10T09:00:00Z")
    huddle.run_huddle(conn, DAY)
    assert _rule_ids(conn) == ["recent_acute_visit", "recent_acute_visit"]
    assert conn.execute("SELECT DISTINCT action FROM huddle_items").fetchall() == [
        ("Review discharge and call patient",)
    ]


def test_recent_acute_visit_does_not_trigger_when_amb_is_later_or_no_acute():
    conn = _conn()
    _patient(conn, "followed", birth="1990-01-01")
    _enc(conn, "followed", "e1", "EMER", "2026-11-01T09:00:00Z")
    _enc(conn, "followed", "e2", "AMB", "2026-11-15T09:00:00Z")
    _patient(conn, "plain", birth="1990-01-01")
    _enc(conn, "plain", "e3", "AMB", "2026-11-15T09:00:00Z")
    huddle.run_huddle(conn, DAY)
    assert _rule_ids(conn) == []


# --- huddle_items table ------------------------------------------------------


def test_items_carry_rule_version_and_columns():
    conn = _conn()
    _patient(conn, "p1")
    huddle.run_huddle(conn, DAY)
    row = conn.execute(
        "SELECT huddle_date, appointment_id, patient_id, rule_id, rule_version, action, status, done_at"
        " FROM huddle_items"
    ).fetchone()
    version = next(r["version"] for r in rules.load_rules() if r["id"] == "awv_due")
    assert row == (DAY, "appt-p1", "p1", "awv_due", version, "Schedule Annual Wellness Visit", "open", None)


def test_only_patients_scheduled_on_the_date_are_evaluated():
    conn = _conn()
    _patient(conn, "p1", appt=False)
    conn.execute("INSERT INTO appointments VALUES ('later', '2027-01-05T09:00:00Z', 'p1', 'pr1')")
    huddle.run_huddle(conn, DAY)
    assert _rule_ids(conn) == []


def test_rerun_does_not_duplicate_and_keeps_done():
    conn = _conn()
    _patient(conn, "p1")
    huddle.run_huddle(conn, DAY)
    conn.execute("UPDATE huddle_items SET status='done', done_at='2027-01-04T10:00:00Z'")
    conn.commit()
    huddle.run_huddle(conn, DAY)
    huddle.run_huddle(conn, DAY)
    rows = conn.execute("SELECT rule_id, status, done_at FROM huddle_items").fetchall()
    assert rows == [("awv_due", "done", "2027-01-04T10:00:00Z")]


def test_rerun_drops_open_item_that_no_longer_applies():
    conn = _conn()
    _patient(conn, "p1")
    huddle.run_huddle(conn, DAY)
    _enc(conn, "p1", "e1", "AMB", "2026-12-01T09:00:00Z", ["G0438"])
    huddle.run_huddle(conn, DAY)
    assert _rule_ids(conn) == []


def test_status_is_restricted():
    conn = _conn()
    _patient(conn, "p1")
    huddle.run_huddle(conn, DAY)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE huddle_items SET status='bogus'")


# --- failure cases -----------------------------------------------------------


def test_unknown_rule_type_names_the_rule_id(tmp_path):
    path = tmp_path / "rules.json"
    path.write_text(
        json.dumps([{"id": "mystery_rule", "version": 1, "name": "x", "action": "y", "type": "nope"}])
    )
    with pytest.raises(rules.RuleError, match="mystery_rule"):
        rules.load_rules(path)


def test_rule_missing_a_field_names_the_rule_id(tmp_path):
    path = tmp_path / "rules.json"
    path.write_text(json.dumps([{"id": "half_rule", "type": "age_without_encounter_code"}]))
    with pytest.raises(rules.RuleError, match="half_rule"):
        rules.load_rules(path)


# --- seed data ---------------------------------------------------------------


def test_seed_data_item_counts_per_rule():
    conn = _conn()
    ingest.load_bundle(conn, json.loads(BUNDLE.read_text(encoding="utf-8")))
    huddle.run_huddle(conn, DAY)
    counts = dict(conn.execute("SELECT rule_id, COUNT(*) FROM huddle_items GROUP BY rule_id"))
    assert counts == {"awv_due": 4, "a1c_overdue": 3, "recent_acute_visit": 3}
