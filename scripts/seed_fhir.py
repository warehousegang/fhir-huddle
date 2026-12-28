"""Write a synthetic FHIR R4 Bundle for one clinic huddle day (2027-01-04).

All data is invented. A fixed seed makes the output identical on every run.
Usage: python scripts/seed_fhir.py [--out PATH]
"""

import argparse
import json
import random
from datetime import date, timedelta
from pathlib import Path

SEED = 203
DEMO_DAY = date(2027, 1, 4)
DEFAULT_OUT = Path(__file__).resolve().parent.parent / "data" / "fhir" / "demo_bundle.json"

ICD10 = "http://hl7.org/fhir/sid/icd-10-cm"
LOINC = "http://loinc.org"
HCPCS = "https://www.cms.gov/Medicare/Coding/HCPCSReleaseCodeSets"
ACT_CODE = "http://terminology.hl7.org/CodeSystem/v3-ActCode"

GIVEN_F = ["Mira", "Tala", "Odel", "Wren", "Ines", "Sela", "Juno", "Pia", "Neve", "Lio"]
GIVEN_M = ["Bram", "Teo", "Ansel", "Kit", "Dov", "Rey", "Oren", "Cass", "Milo", "Ewan"]
FAMILY = ["Testco" + s for s in ("rn", "ve", "ra", "le", "ny", "sk", "mb", "ld", "ft", "rd")]
FAMILY += ["Demoson" + str(n) for n in range(1, 11)]

PRACTITIONERS = [
    ("pr1", "Fable", "Sample"),
    ("pr2", "Quill", "Example"),
    ("pr3", "Ember", "Mock"),
]

# (age, sex, awv, hba1c, er_after, appointment)
#   awv: "recent" (within 12 months), "old" (over 12 months ago) or None
#   hba1c: None (not diabetic), "tested" (within 6 months) or "stale" (older / never)
#   er_after: EMER/IMP encounter after the last office visit
SPECS = [
    (72, "F", "recent", None, None, True),
    (70, "M", None, None, None, True),
    (68, "F", "old", "tested", None, True),
    (75, "M", None, "stale", "EMER", True),
    (66, "F", "recent", "stale", None, True),
    (81, "M", "old", None, "IMP", True),
    (59, "F", None, "tested", None, True),
    (62, "M", None, "stale", None, True),
    (45, "F", None, None, None, True),
    (38, "M", None, None, "EMER", True),
    (52, "F", None, None, None, True),
    (67, "M", "recent", "tested", None, True),
    (71, "F", None, None, None, False),
    (64, "M", None, None, None, False),
    (77, "F", "recent", None, "IMP", False),
    (55, "F", None, "stale", None, False),
    (49, "M", None, None, None, False),
    (33, "F", None, None, None, False),
    (69, "M", "old", "tested", "EMER", False),
    (41, "F", None, None, None, False),
]


def _ref(kind, rid):
    return {"reference": kind + "/" + rid}


def _coding(system, code, display):
    return {"coding": [{"system": system, "code": code, "display": display}]}


def _stamp(day, hour=9):
    return day.isoformat() + "T" + str(hour).zfill(2) + ":00:00Z"


def _encounter(rid, pid, day, cls, display, awv_code=None):
    enc = {
        "resourceType": "Encounter",
        "id": rid,
        "status": "finished",
        "class": {"system": ACT_CODE, "code": cls, "display": display},
        "subject": _ref("Patient", pid),
        "period": {"start": _stamp(day), "end": _stamp(day, 10)},
    }
    if awv_code:
        enc["type"] = [_coding(HCPCS, awv_code, "Annual Wellness Visit")]
    return enc


def _practitioner(rid, given, family):
    return {
        "resourceType": "Practitioner",
        "id": rid,
        "name": [{"family": family, "given": [given], "prefix": ["Dr."]}],
    }


def _diabetes(pid):
    return {
        "resourceType": "Condition",
        "id": "cond-" + pid + "-dm",
        "clinicalStatus": _coding(
            "http://terminology.hl7.org/CodeSystem/condition-clinical", "active", "Active"
        ),
        "code": _coding(ICD10, "E11.9", "Type 2 diabetes mellitus without complications"),
        "subject": _ref("Patient", pid),
    }


def _hba1c(pid, day, value):
    return {
        "resourceType": "Observation",
        "id": "obs-" + pid + "-a1c",
        "status": "final",
        "code": _coding(LOINC, "4548-4", "Hemoglobin A1c/Hemoglobin.total in Blood"),
        "subject": _ref("Patient", pid),
        "effectiveDateTime": _stamp(day, 8),
        "valueQuantity": {
            "value": value,
            "unit": "%",
            "system": "http://unitsofmeasure.org",
            "code": "%",
        },
    }


def _appointment(pid, practitioner, hour):
    return {
        "resourceType": "Appointment",
        "id": "appt-" + pid,
        "status": "booked",
        "start": _stamp(DEMO_DAY, hour),
        "end": DEMO_DAY.isoformat() + "T" + str(hour).zfill(2) + ":30:00Z",
        "participant": [
            {"actor": _ref("Patient", pid), "status": "accepted"},
            {"actor": _ref("Practitioner", practitioner), "status": "accepted"},
        ],
    }


def build_resources():
    rng = random.Random(SEED)
    res = [_practitioner(*p) for p in PRACTITIONERS]
    families = rng.sample(FAMILY, len(SPECS))
    appt_no = 0
    for i, (age, sex, awv, hba1c, er_after, appt) in enumerate(SPECS):
        pid = "pt" + str(i + 1).zfill(2)
        given = rng.choice(GIVEN_F if sex == "F" else GIVEN_M)
        birth = DEMO_DAY - timedelta(days=age * 365 + 90 + rng.randrange(0, 180))
        res.append(
            {
                "resourceType": "Patient",
                "id": pid,
                "name": [{"family": families[i], "given": [given]}],
                "gender": "female" if sex == "F" else "male",
                "birthDate": birth.isoformat(),
            }
        )
        # Every patient has an ordinary office visit; an AWV is another office visit.
        last_office = DEMO_DAY - timedelta(days=rng.randrange(20, 150))
        res.append(_encounter("enc-" + pid + "-office", pid, last_office, "AMB", "ambulatory"))
        if awv:
            lo, hi = (60, 300) if awv == "recent" else (400, 600)
            awv_day = DEMO_DAY - timedelta(days=rng.randrange(lo, hi))
            code = "G0438" if i % 2 else "G0439"
            res.append(_encounter("enc-" + pid + "-awv", pid, awv_day, "AMB", "ambulatory", code))
            last_office = max(last_office, awv_day)
        if er_after:
            er_day = min(last_office + timedelta(days=rng.randrange(3, 20)), DEMO_DAY - timedelta(days=1))
            disp = "emergency" if er_after == "EMER" else "inpatient encounter"
            res.append(_encounter("enc-" + pid + "-" + er_after.lower(), pid, er_day, er_after, disp))
        if hba1c:
            res.append(_diabetes(pid))
            span = (20, 170) if hba1c == "tested" else (230, 400)
            lab_day = DEMO_DAY - timedelta(days=rng.randrange(*span))
            value = round(rng.uniform(6.2, 9.4), 1)
            # Some "stale" diabetics have an old result, others have none at all.
            if hba1c == "tested" or i % 2 == 0:
                res.append(_hba1c(pid, lab_day, value))
        if appt:
            hour = min(8 + appt_no * 2 // 3, 15)  # 8:00 .. 15:00 starts, done by 16:00
            res.append(_appointment(pid, PRACTITIONERS[i % len(PRACTITIONERS)][0], hour))
            appt_no += 1
    return res


def build_bundle():
    entries = [
        {"fullUrl": "urn:uuid:" + r["resourceType"] + "-" + r["id"], "resource": r} for r in build_resources()
    ]
    return {
        "resourceType": "Bundle",
        "id": "demo-huddle-2027-01-04",
        "type": "collection",
        "entry": entries,
    }


def render():
    return json.dumps(build_bundle(), indent=2) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(render(), encoding="utf-8", newline="\n")
    print("wrote", args.out)


if __name__ == "__main__":
    main()
