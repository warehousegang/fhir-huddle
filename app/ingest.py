"""Load a FHIR R4 Bundle: keep every resource raw, then normalize the clinical ones.

A resource that cannot be normalized stays in the raw table, is skipped in the
clinical tables, and is logged with its id. The load never stops for it.
"""

import json
import logging
from datetime import UTC, datetime

log = logging.getLogger(__name__)

HCPCS_SYSTEM = "https://www.cms.gov/Medicare/Coding/HCPCSReleaseCodeSets"


def _ref_id(ref, kind):
    """Id from a 'Kind/id' reference of the wanted kind, else None."""
    if isinstance(ref, dict):
        ref = ref.get("reference")
    if isinstance(ref, str) and ref.startswith(kind + "/") and len(ref) > len(kind) + 1:
        return ref.split("/", 1)[1]
    return None


def _first_code(concept):
    return concept["coding"][0]["code"]


def _require(value, name):
    if value in (None, "", [], {}):
        raise ValueError("missing " + name)
    return value


def _actor(resource, kind):
    for part in resource["participant"]:
        found = _ref_id(part.get("actor"), kind)
        if found:
            return found
    raise ValueError("missing " + kind.lower() + " participant")


def _patient_ref(resource):
    return _require(_ref_id(resource.get("subject"), "Patient"), "subject")


def _patient(r):
    return "patients", (
        r["id"],
        _require(r.get("birthDate"), "birthDate"),
        _require(r.get("gender"), "gender"),
    )


def _appointment(r):
    return "appointments", (
        r["id"],
        _require(r.get("start"), "start"),
        _actor(r, "Patient"),
        _actor(r, "Practitioner"),
    )


def _condition(r):
    return "conditions", (r["id"], _patient_ref(r), _require(_first_code(r["code"]), "code"))


def _observation(r):
    code = _require(_first_code(r["code"]), "code")
    qty = r.get("valueQuantity") or {}
    return "observations", (
        r["id"],
        _patient_ref(r),
        code,
        qty.get("value"),
        qty.get("unit"),
        r.get("effectiveDateTime"),
    )


def _encounter(r):
    period = r["period"]
    codes = [
        c["code"]
        for t in r.get("type", [])
        for c in t.get("coding", [])
        if c.get("system") == HCPCS_SYSTEM and c.get("code")
    ]
    return "encounters", (
        r["id"],
        _patient_ref(r),
        _require(r["class"].get("code"), "class"),
        _require(period.get("start"), "period.start"),
        period.get("end"),
        json.dumps(codes),
    )


NORMALIZERS = {
    "Patient": _patient,
    "Appointment": _appointment,
    "Condition": _condition,
    "Observation": _observation,
    "Encounter": _encounter,
}

COLUMN_COUNT = {"patients": 3, "appointments": 4, "conditions": 3, "observations": 6, "encounters": 6}
TABLE_FOR_TYPE = {
    "Patient": "patients",
    "Appointment": "appointments",
    "Condition": "conditions",
    "Observation": "observations",
    "Encounter": "encounters",
}


def _store_raw(conn, rtype, rid, resource, now):
    conn.execute(
        "INSERT OR REPLACE INTO raw_fhir_resources (resource_type, resource_id, payload, loaded_at)"
        " VALUES (?, ?, ?, ?)",
        (rtype, rid, json.dumps(resource), now),
    )


def _normalize(conn, rtype, rid, resource):
    """Write one normalized row; return False (and log) if the resource is unusable."""
    table = TABLE_FOR_TYPE[rtype]
    # A previously good row must not outlive a resource that is now invalid.
    conn.execute("DELETE FROM " + table + " WHERE id = ?", (rid,))
    try:
        table, row = NORMALIZERS[rtype](resource)
    except (KeyError, IndexError, TypeError, AttributeError, ValueError) as exc:
        log.warning("skipped %s/%s in normalization: %s %s", rtype, rid, type(exc).__name__, exc)
        return False
    marks = ", ".join("?" * COLUMN_COUNT[table])
    conn.execute("INSERT OR REPLACE INTO " + table + " VALUES (" + marks + ")", row)
    return True


def load_bundle(conn, bundle):
    """Load a Bundle into the database. Safe to run again: rows are replaced by id."""
    now = datetime.now(UTC).isoformat()
    stats = {"raw": 0, "normalized": 0, "skipped": 0}
    for entry in bundle.get("entry", []):
        resource = entry.get("resource") if isinstance(entry, dict) else None
        rtype = resource.get("resourceType") if isinstance(resource, dict) else None
        rid = resource.get("id") if isinstance(resource, dict) else None
        if not isinstance(rtype, str) or not isinstance(rid, str) or not rid:
            log.warning("skipped entry without resourceType or id: %.200s", json.dumps(entry))
            stats["skipped"] += 1
            continue
        _store_raw(conn, rtype, rid, resource, now)
        stats["raw"] += 1
        if rtype in NORMALIZERS:
            if _normalize(conn, rtype, rid, resource):
                stats["normalized"] += 1
            else:
                stats["skipped"] += 1
        conn.commit()
    return stats
