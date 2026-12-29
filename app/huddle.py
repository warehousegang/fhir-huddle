"""Run the care-gap rules for one clinic day and write huddle items."""

import json
from datetime import UTC, date, datetime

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


def _display_name(conn, rtype, rid):
    """'Prefix Given Family' from the raw FHIR resource, or the id if it has no name."""
    row = conn.execute(
        "SELECT payload FROM raw_fhir_resources WHERE resource_type = ? AND resource_id = ?", (rtype, rid)
    ).fetchone()
    names = (json.loads(row[0]).get("name") or []) if row else []
    if not names:
        return rid
    n = names[0]
    parts = [*n.get("prefix", []), *n.get("given", []), n.get("family", "")]
    return " ".join(p for p in parts if p) or rid


def _item(row):
    return {
        "id": row[0],
        "rule_id": row[1],
        "rule_version": row[2],
        "action": row[3],
        "status": row[4],
        "done_at": row[5],
    }


ITEM_COLUMNS = "rowid, rule_id, rule_version, action, status, done_at"


def huddle_view(conn, huddle_date):
    """Run the rules for the date, then return its appointments in time order with their items."""
    run_huddle(conn, huddle_date)
    on = date.fromisoformat(huddle_date)
    appointments = []
    rows = conn.execute(
        "SELECT a.id, a.start_time, a.patient_id, a.practitioner_id, p.birth_date"
        " FROM appointments a LEFT JOIN patients p ON p.id = a.patient_id"
        " WHERE a.start_time LIKE ? ORDER BY a.start_time, a.id",
        (huddle_date + "%",),
    ).fetchall()
    for appointment_id, start, patient_id, practitioner_id, birth in rows:
        try:
            born = date.fromisoformat(birth or "")
            age = on.year - born.year - ((on.month, on.day) < (born.month, born.day))
        except ValueError:
            age = None
        items = conn.execute(
            f"SELECT {ITEM_COLUMNS} FROM huddle_items"
            " WHERE huddle_date = ? AND appointment_id = ? ORDER BY rowid",
            (huddle_date, appointment_id),
        ).fetchall()
        appointments.append(
            {
                "appointment_id": appointment_id,
                "time": start,
                "patient_id": patient_id,
                "patient_name": _display_name(conn, "Patient", patient_id),
                "age": age,
                "practitioner": _display_name(conn, "Practitioner", practitioner_id),
                "items": [_item(r) for r in items],
            }
        )
    return {"date": huddle_date, "appointments": appointments}


def mark_done(conn, item_id):
    """Set an item to done and stamp done_at (UTC). A second call keeps the first done_at.

    Returns the updated item dict, or None if there is no such item.
    """
    conn.execute(
        "UPDATE huddle_items SET status = 'done', done_at = ? WHERE rowid = ? AND status = 'open'",
        (datetime.now(UTC).isoformat(timespec="seconds"), item_id),
    )
    conn.commit()
    row = conn.execute(f"SELECT {ITEM_COLUMNS} FROM huddle_items WHERE rowid = ?", (item_id,)).fetchone()
    return _item(row) if row else None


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
