"""Run the care-gap rules for one clinic day and write huddle items."""

import json
from datetime import date

from app import rules as rules_mod


def patient_record(conn, patient_id):
    """Everything the rules need about one patient, as plain dicts and lists."""
    row = conn.execute("SELECT birth_date FROM patients WHERE id = ?", (patient_id,)).fetchone()
    encounters = [
        {"class_code": c, "start_time": s, "hcpcs_codes": json.loads(h)}
        for c, s, h in conn.execute(
            "SELECT class_code, start_time, hcpcs_codes FROM encounters WHERE patient_id = ?", (patient_id,)
        )
    ]
    conditions = [
        r[0] for r in conn.execute("SELECT icd10_code FROM conditions WHERE patient_id = ?", (patient_id,))
    ]
    observations = [
        {"loinc_code": loinc, "effective_date": eff}
        for loinc, eff in conn.execute(
            "SELECT loinc_code, effective_date FROM observations WHERE patient_id = ?", (patient_id,)
        )
    ]
    return {
        "id": patient_id,
        "birth_date": row[0] if row else None,
        "encounters": encounters,
        "conditions": conditions,
        "observations": observations,
    }


def run_huddle(conn, huddle_date, rules=None):
    """Evaluate every rule for each patient scheduled on `huddle_date` (YYYY-MM-DD).

    Safe to run again for the same date: an item is keyed by (date, appointment, rule),
    so nothing is duplicated and a `done` item stays done. Open items that no longer
    apply are removed. Returns the number of items for the date.
    """
    on = date.fromisoformat(huddle_date)
    rules = rules_mod.load_rules() if rules is None else rules
    appointments = conn.execute(
        "SELECT id, patient_id FROM appointments WHERE start_time LIKE ? ORDER BY start_time, id",
        (huddle_date + "%",),
    ).fetchall()
    wanted = set()
    for appointment_id, patient_id in appointments:
        patient = patient_record(conn, patient_id)
        for rule in rules:
            if not rules_mod.evaluate(rule, patient, on):
                continue
            wanted.add((appointment_id, rule["id"]))
            conn.execute(
                "INSERT INTO huddle_items"
                " (huddle_date, appointment_id, patient_id, rule_id, rule_version, action)"
                " VALUES (?, ?, ?, ?, ?, ?)"
                " ON CONFLICT (huddle_date, appointment_id, rule_id) DO UPDATE SET"
                " rule_version = excluded.rule_version, action = excluded.action WHERE status = 'open'",
                (huddle_date, appointment_id, patient_id, rule["id"], rule["version"], rule["action"]),
            )
    for appointment_id, rule_id in conn.execute(
        "SELECT appointment_id, rule_id FROM huddle_items WHERE huddle_date = ? AND status = 'open'",
        (huddle_date,),
    ).fetchall():
        if (appointment_id, rule_id) not in wanted:
            conn.execute(
                "DELETE FROM huddle_items WHERE huddle_date = ? AND appointment_id = ? AND rule_id = ?",
                (huddle_date, appointment_id, rule_id),
            )
    conn.commit()
    return conn.execute("SELECT COUNT(*) FROM huddle_items WHERE huddle_date = ?", (huddle_date,)).fetchone()[
        0
    ]
